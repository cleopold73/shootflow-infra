import json
import os
import re
import subprocess


ECR_SOURCE = b"shootflow_infra/ecr_stack.py"
ECR_PATHS = {
    ECR_SOURCE,
    b".github/scripts/check-current-main.sh",
    b".github/scripts/ecr_only_push.py",
    b".github/workflows/deploy-infra.yml",
    b"README.md",
    b"tests/unit/test_ecr_only_push.py",
    b"tests/unit/test_ecr_stack.py",
}
# Needed for the trust-preparation push that replaces this empty CDK test.
# Remove this exception after that push has merged.
RETIRED_PLACEHOLDER = (b"D", b"tests/unit/test_shootflow_infra_stack.py")


def ecr_changes_only(before, after):
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (before, after)):
        return False
    subprocess.run(
        ["git", "merge-base", "--is-ancestor", before, after],
        capture_output=True,
        check=True,
    )
    # Treat both ends of a rename as changes, independent of Git's similarity score.
    diff = subprocess.check_output(
        ["git", "diff", "--no-renames", "--name-status", "-z", before, after, "--"],
        stderr=subprocess.PIPE,
    )
    fields = diff.split(b"\0")
    changes = set(zip(fields[::2], fields[1::2]))
    return (b"M", ECR_SOURCE) in changes and all(
        (status in {b"A", b"M"} and path in ECR_PATHS)
        or (status, path) == RETIRED_PLACEHOLDER
        for status, path in changes
    )


def github_get(path):
    return json.loads(
        subprocess.check_output(["gh", "api", path], stderr=subprocess.PIPE, timeout=20)
    )


def previous_push_deployed(repository, before):
    workflow = f"repos/{repository}/actions/workflows/deploy-infra.yml"
    runs = github_get(
        f"{workflow}/runs?branch=main&event=push&status=success&head_sha={before}&per_page=1"
    )["workflow_runs"]
    if not runs:
        return False
    run = runs[0]
    if (run["head_sha"], run["head_branch"], run["event"], run["conclusion"]) != (
        before,
        "main",
        "push",
        "success",
    ):
        return False
    attempt = (
        f"repos/{repository}/actions/runs/{run['id']}/attempts/{run['run_attempt']}"
    )
    jobs = github_get(f"{attempt}/jobs?per_page=100")["jobs"]
    # Preserve the application rollout when this push supersedes its predecessor.
    return {"deploy_dev", "deploy_production"} <= {
        job["name"] for job in jobs if job["conclusion"] == "success"
    }


def ecr_only_push(repository, before, after):
    try:
        return ecr_changes_only(before, after) and previous_push_deployed(
            repository, before
        )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return False


if __name__ == "__main__":
    result = ecr_only_push(
        os.environ["GITHUB_REPOSITORY"],
        os.getenv("PUSH_BEFORE", ""),
        os.environ["GITHUB_SHA"],
    )
    print(f"ecr_only={str(result).lower()}")
