import hashlib
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

import retire

SHA = "a" * 40
DEV, PROD, ECR = retire.NAMES.values()


@pytest.fixture
def dispatch(monkeypatch):
    for key, value in {
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REPOSITORY": retire.REPO,
        "GITHUB_REPOSITORY_ID": "1033483814",
        "GITHUB_REPOSITORY_OWNER_ID": "4400092",
        "GITHUB_ACTOR_ID": "4400092",
        "GITHUB_ACTOR": "cleopold73",
        "GITHUB_TRIGGERING_ACTOR": "cleopold73",
        "GITHUB_RUN_ATTEMPT": "1",
        "GITHUB_RUN_ID": "17",
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_SHA": SHA,
        "APPROVED_SHA": SHA,
        "TARGET": "production",
        "CONFIRMATION": "DELETE production WITHOUT BACKUP",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(retire, "output", Mock(side_effect=[SHA, "aws-cli/2.39.3"] * 2))
    pr = dict(
        merged_at="now",
        merge_commit_sha=SHA,
        base=dict(repo=dict(id=1033483814), ref="main"),
    )
    run = dict(
        event="push", head_sha=SHA, head_branch="main", conclusion="success", id=1
    )
    job = dict(name="validate", conclusion="success")
    api = [[pr], {"workflow_runs": [run]}, {"jobs": [job]}]
    main = {"sha": SHA}
    monkeypatch.setattr(
        retire,
        "github",
        Mock(side_effect=api + [{"object": {"sha": SHA}}] + api + [{"object": main}]),
    )
    return dict(pr=pr, run=run, job=job, main=main)


@pytest.mark.parametrize(
    "key",
    [
        "GITHUB_EVENT_NAME",
        "GITHUB_REPOSITORY",
        "GITHUB_REPOSITORY_ID",
        "GITHUB_REPOSITORY_OWNER_ID",
        "GITHUB_ACTOR_ID",
        "GITHUB_ACTOR",
        "GITHUB_TRIGGERING_ACTOR",
        "GITHUB_RUN_ATTEMPT",
        "GITHUB_REF",
        "APPROVED_SHA",
        "TARGET",
        "CONFIRMATION",
    ],
)
def test_wrong_dispatch(dispatch, monkeypatch, key):
    monkeypatch.setenv(key, "other")
    with pytest.raises(RuntimeError, match="Unapproved"):
        retire.retire()


def deletion(name, token="retire-16"):
    pin = retire.PINS[name]
    root = dict(PhysicalResourceId=pin["StackId"], ClientRequestToken=token)
    return [
        dict(root, ResourceStatus="DELETE_COMPLETE"),
        *(
            dict(
                LogicalResourceId=logical,
                ClientRequestToken=token,
                ResourceStatus="DELETE_SKIPPED",
            )
            for logical in pin["retained"]
        ),
        dict(root, ResourceStatus="DELETE_IN_PROGRESS"),
        dict(ResourceStatus="DELETE_SKIPPED", ClientRequestToken="old-update"),
    ]


@pytest.fixture
def cloud(monkeypatch):
    caller = dict(
        Account=retire.ACCOUNT,
        Arn=f"arn:aws:sts::{retire.ACCOUNT}:assumed-role/{retire.ROLE}/test",
    )
    template = {"b": 1, "a": 2}
    expected = hashlib.sha256(b'{"a":2,"b":1}').hexdigest()
    for pin in retire.PINS.values():
        monkeypatch.setitem(pin, "sha256", expected)
    live = {name: dict(pin, StackName=name) for name, pin in retire.PINS.items()}
    events = {name: deletion(name) for name in live}
    deleted = []

    def aws(service, operation, *args):
        if service == "sts":
            return caller
        assert service == "cloudformation"
        stack_id = args[args.index("--stack-name") + 1]
        name = stack_id.split("/")[1]
        assert stack_id == retire.PINS[name]["StackId"]
        if operation == "describe-stacks":
            return {"Stacks": [live[name]]}
        if operation == "get-template":
            assert args[-2:] == ("--template-stage", "Original")
            return {"TemplateBody": json.dumps(template)}
        if operation == "describe-stack-events":
            return {"StackEvents": events[name]}
        if operation == "delete-stack":
            deleted.append(name)
            assert args == (
                "--stack-name",
                stack_id,
                "--client-request-token",
                "retire-17",
                "--deletion-mode",
                "STANDARD",
            )
        elif operation == "wait":
            assert args == ("stack-delete-complete", "--stack-name", stack_id)
            live[name]["StackStatus"] = "DELETE_COMPLETE"
            events[name] = deletion(name, "retire-17")
        else:
            pytest.fail(operation)

    monkeypatch.setattr(retire, "aws", aws)
    return caller, template, live, events, deleted


@pytest.mark.parametrize(
    "target,priors", [("development", []), ("production", [DEV]), ("ecr", [DEV, PROD])]
)
def test_only_selected_stack(dispatch, cloud, monkeypatch, target, priors):
    _, _, live, _, deleted = cloud
    monkeypatch.setenv("TARGET", target)
    monkeypatch.setenv("CONFIRMATION", f"DELETE {target} WITHOUT BACKUP")
    for prior in priors:
        live[prior]["StackStatus"] = "DELETE_COMPLETE"
    retire.retire()
    assert deleted == [retire.NAMES[target]]


@pytest.mark.parametrize(
    "index,key,value",
    [
        ("pr", "merged_at", None),
        ("pr", "merge_commit_sha", "old"),
        ("run", "conclusion", "failure"),
        ("job", "conclusion", "skipped"),
        ("main", "sha", "new"),
        ("caller", "Account", "wrong"),
        ("caller", "Arn", "other"),
        ("template", "a", 3),
        ("current", "StackId", "other"),
        ("current", "RoleARN", "other"),
        ("current", "LastUpdatedTime", "new"),
        ("current", "StackStatus", "DELETE_FAILED"),
        ("current", "EnableTerminationProtection", True),
        ("prior", "StackStatus", "DELETE_IN_PROGRESS"),
        ("skip", "LogicalResourceId", "Other"),
        ("skip", "ClientRequestToken", "stale"),
    ],
)
def test_block_before_delete(dispatch, cloud, index, key, value):
    caller, template, live, events, deleted = cloud
    live[DEV]["StackStatus"] = "DELETE_COMPLETE"
    objects = dict(
        **dispatch,
        caller=caller,
        template=template,
        current=live[PROD],
        prior=live[DEV],
        skip=events[DEV][1],
    )
    objects[index][key] = value
    with pytest.raises(RuntimeError):
        retire.retire()
    assert not deleted


def test_incomplete_retention_evidence(cloud):
    _, _, live, events, _ = cloud
    live[DEV]["StackStatus"] = "DELETE_COMPLETE"
    events[DEV].pop(1)
    with pytest.raises(RuntimeError, match="retained"):
        retire.verify_deleted(DEV)


def test_ecr_requires_both_applications_deleted(dispatch, cloud, monkeypatch):
    _, _, live, _, deleted = cloud
    monkeypatch.setenv("TARGET", "ecr")
    monkeypatch.setenv("CONFIRMATION", "DELETE ecr WITHOUT BACKUP")
    live[DEV]["StackStatus"] = "DELETE_COMPLETE"
    with pytest.raises(RuntimeError, match="still present"):
        retire.retire()
    assert not deleted


def test_deployment_paths_removed():
    workflow = Path(".github/workflows/deploy-infra.yml").read_text()
    jobs = yaml.safe_load(workflow)["jobs"]
    assert set(jobs) == {"validate", "retire"}
    assert "permissions" not in jobs["validate"]
    assert jobs["retire"]["environment"] == "production"
    assert "github.event_name == 'workflow_dispatch'" in jobs["retire"]["if"]
    assert "cdk deploy" not in workflow
    assert all(
        len(step["uses"].split("@")[-1]) == 40
        for job in jobs.values()
        for step in job["steps"]
        if "uses" in step
    )
