import json
from pathlib import Path
import runpy
import subprocess

import pytest


ecr_only_push = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / ".github/scripts/ecr_only_push.py")
)["ecr_only_push"]
REPOSITORY = "cleopold73/shootflow-infra"
RUN_ID = 1235
ECR_SOURCE = "shootflow_infra/ecr_stack.py"
INFRA_SOURCE = "shootflow_infra/shootflow_infra_stack.py"
OLD_TEST = "tests/unit/test_shootflow_infra_stack.py"


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def write(path, content):
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content)


def commit():
    git("add", "-A")
    git("commit", "-qm", "fixture")
    return git("rev-parse", "HEAD")


def check_push(before, after, attempt=1):
    return ecr_only_push(REPOSITORY, before, after, RUN_ID, attempt)


@pytest.fixture
def before(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    git("config", "commit.gpgsign", "false")
    for path in (ECR_SOURCE, INFRA_SOURCE, OLD_TEST, "README.md"):
        write(path, f"original {path}\n")
    return commit()


@pytest.fixture
def actions(before, monkeypatch):
    prior = {
        "id": 1234,
        "run_number": 15,
        "run_attempt": 2,
        "head_sha": before,
        "head_branch": "main",
        "event": "push",
        "conclusion": "success",
    }
    current = {
        "id": RUN_ID,
        "run_number": 17,
        "run_attempt": 1,
        "head_branch": "main",
        "event": "push",
    }
    dispatch = {"run_number": 16, "head_branch": "main", "event": "workflow_dispatch"}
    runs = [prior, dispatch, current]
    api = {
        f"repos/{REPOSITORY}/actions/workflows/deploy-infra.yml/runs?per_page=30": {
            "workflow_runs": runs
        },
        f"repos/{REPOSITORY}/actions/runs/1234/attempts/2/jobs?per_page=100": {
            "jobs": [
                {"name": "deploy_dev", "conclusion": "success"},
                {"name": "deploy_production", "conclusion": "success"},
            ]
        },
    }
    checked_output = subprocess.check_output

    def fake_gh(command, **kwargs):
        if command[:2] == ["gh", "api"]:
            endpoint = command[2]
            if endpoint not in api:
                pytest.fail(f"Unexpected GitHub Actions lookup: {endpoint}")
            current.setdefault("head_sha", git("rev-parse", "HEAD"))
            response = api[endpoint]
            if isinstance(response, Exception):
                raise response
            return json.dumps(response).encode()
        return checked_output(command, **kwargs)

    monkeypatch.setattr(subprocess, "check_output", fake_gh)
    return runs, prior, current, api


@pytest.fixture
def reject_actions_lookup(monkeypatch):
    def unexpected_lookup(*args):
        pytest.fail("This push must be rejected before consulting GitHub Actions")

    monkeypatch.setitem(
        ecr_only_push.__globals__, "previous_push_deployed", unexpected_lookup
    )


def test_ecr_only_push_with_exact_completed_previous_deployments(before, actions):
    write(ECR_SOURCE, "updated ECR trust\n")
    write("README.md", "updated ECR deployment instructions\n")
    write("tests/unit/test_ecr_stack.py", "test new ECR trust\n")
    write(".github/scripts/ecr_only_push.py", "new workflow guard\n")
    write(".github/workflows/deploy-infra.yml", "use the workflow guard\n")
    Path(OLD_TEST).unlink()

    assert check_push(before, commit())


@pytest.mark.parametrize(
    "scenario", ["mixed", "rename", "type-change", "no-ecr", "no-change"]
)
def test_unconfirmed_file_scope_uses_ordinary_deployment(
    before, scenario, reject_actions_lookup
):
    if scenario in {"mixed", "rename", "type-change"}:
        write(ECR_SOURCE, "updated ECR trust\n")
    if scenario == "mixed":
        write(INFRA_SOURCE, "updated application\n")
    elif scenario == "rename":
        Path(INFRA_SOURCE).rename("tests/unit/test_ecr_stack.py")
    elif scenario == "type-change":
        Path("README.md").unlink()
        Path("README.md").symlink_to(ECR_SOURCE)
    elif scenario == "no-ecr":
        write("README.md", "updated ECR deployment instructions\n")
    after = before if scenario == "no-change" else commit()

    assert not check_push(before, after)


@pytest.mark.parametrize("unknown", ["", "0" * 40, "f" * 40, "main"])
def test_unknown_before_uses_ordinary_deployment(
    before, unknown, reject_actions_lookup
):
    write(ECR_SOURCE, "updated ECR trust\n")

    assert not check_push(unknown, commit())


@pytest.mark.parametrize(
    "scenario",
    [
        "no-run",
        "wrong-sha",
        "wrong-current-id",
        "wrong-current-sha",
        "wrong-current-attempt",
        "run-number-gap",
        "failed-dev",
        "skipped-prod",
        "api-error",
    ],
)
def test_unconfirmed_previous_deployments_use_ordinary_deployment(
    before, actions, scenario
):
    runs, prior, current, api = actions
    runs_url, jobs_url = api.keys()
    if scenario == "no-run":
        runs.remove(prior)
    elif scenario == "wrong-sha":
        prior["head_sha"] = "f" * 40
    elif scenario == "wrong-current-id":
        current["id"] = 9876
    elif scenario == "wrong-current-sha":
        current["head_sha"] = "f" * 40
    elif scenario == "wrong-current-attempt":
        current["run_attempt"] = 2
    elif scenario == "run-number-gap":
        runs.pop(1)
    elif scenario == "failed-dev":
        api[jobs_url]["jobs"][0]["conclusion"] = "failure"
    elif scenario == "skipped-prod":
        api[jobs_url]["jobs"][1]["conclusion"] = "skipped"
    else:
        api[runs_url] = subprocess.CalledProcessError(1, ["gh", "api"])
    write(ECR_SOURCE, "updated ECR trust\n")

    assert not check_push(before, commit())


def test_previous_failed_push_cannot_reuse_a_successful_run_with_same_sha(
    before, actions
):
    runs, prior, _, _ = actions
    runs.extend(
        [
            {**prior, "id": 1200, "run_number": 13},
            {**prior, "id": 1201, "run_number": 14, "head_sha": "f" * 40},
        ]
    )
    prior["conclusion"] = "failure"
    write(ECR_SOURCE, "updated ECR trust\n")

    assert not check_push(before, commit())


def test_older_current_push_cannot_use_proof_when_a_newer_push_exists(before, actions):
    runs, prior, _, _ = actions
    runs.append({**prior, "id": 1300, "run_number": 18})
    write(ECR_SOURCE, "updated ECR trust\n")

    assert not check_push(before, commit())


def test_rerunning_workflow_uses_ordinary_deployment(before, actions):
    _, _, _, api = actions
    api.clear()
    write(ECR_SOURCE, "updated ECR trust\n")

    assert not check_push(before, commit(), attempt=2)


def test_nonancestor_before_uses_ordinary_deployment(before, reject_actions_lookup):
    write(ECR_SOURCE, "first history\n")
    first = commit()
    git("checkout", "--detach", "-q", before)
    write(ECR_SOURCE, "unrelated history\n")

    assert not check_push(first, commit())
