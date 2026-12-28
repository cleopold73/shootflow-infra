import json
from pathlib import Path
import runpy
import subprocess

import pytest


ecr_only_push = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / ".github/scripts/ecr_only_push.py")
)["ecr_only_push"]
REPOSITORY = "cleopold73/shootflow-infra"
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
    run = {
        "id": 1234,
        "run_attempt": 2,
        "head_sha": before,
        "head_branch": "main",
        "event": "push",
        "conclusion": "success",
    }
    api = {
        f"repos/{REPOSITORY}/actions/workflows/deploy-infra.yml/runs?branch=main&event=push&status=success&head_sha={before}&per_page=1": {
            "workflow_runs": [run]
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
            response = api[command[2]]
            if isinstance(response, Exception):
                raise response
            return json.dumps(response).encode()
        return checked_output(command, **kwargs)

    monkeypatch.setattr(subprocess, "check_output", fake_gh)
    return list(api.values()), api


def test_ecr_only_push_with_exact_completed_previous_deployments(before, actions):
    write(ECR_SOURCE, "updated ECR trust\n")
    write("README.md", "updated ECR deployment instructions\n")
    write("tests/unit/test_ecr_stack.py", "test new ECR trust\n")
    write(".github/scripts/ecr_only_push.py", "new workflow guard\n")
    write(".github/workflows/deploy-infra.yml", "use the workflow guard\n")
    Path(OLD_TEST).unlink()

    assert ecr_only_push(REPOSITORY, before, commit())


@pytest.mark.parametrize(
    "scenario", ["mixed", "rename", "type-change", "no-ecr", "no-change"]
)
def test_unconfirmed_file_scope_uses_ordinary_deployment(before, scenario):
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

    assert not ecr_only_push(REPOSITORY, before, after)


@pytest.mark.parametrize("unknown", ["", "0" * 40, "f" * 40, "main"])
def test_unknown_before_uses_ordinary_deployment(before, unknown):
    write(ECR_SOURCE, "updated ECR trust\n")

    assert not ecr_only_push(REPOSITORY, unknown, commit())


@pytest.mark.parametrize(
    "scenario", ["no-run", "wrong-sha", "failed-dev", "skipped-prod", "api-error"]
)
def test_unconfirmed_previous_deployments_use_ordinary_deployment(
    before, actions, scenario
):
    (runs, jobs), api = actions
    if scenario == "no-run":
        runs["workflow_runs"].clear()
    elif scenario == "wrong-sha":
        runs["workflow_runs"][0]["head_sha"] = "f" * 40
    elif scenario == "failed-dev":
        jobs["jobs"][0]["conclusion"] = "failure"
    elif scenario == "skipped-prod":
        jobs["jobs"][1]["conclusion"] = "skipped"
    else:
        api[next(iter(api))] = subprocess.CalledProcessError(1, ["gh", "api"])
    write(ECR_SOURCE, "updated ECR trust\n")

    assert not ecr_only_push(REPOSITORY, before, commit())


def test_nonancestor_before_uses_ordinary_deployment(before):
    write(ECR_SOURCE, "first history\n")
    first = commit()
    git("checkout", "--detach", "-q", before)
    write(ECR_SOURCE, "unrelated history\n")

    assert not ecr_only_push(REPOSITORY, first, commit())
