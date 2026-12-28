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


def previous_push_deployed(repository, before, after, run_id, run_attempt):
    if run_attempt != 1:
        return False
    workflow = f"repos/{repository}/actions/workflows/deploy-infra.yml"
    # Keep all events in the first page so PR and dispatch runs can account for gaps.
    runs = sorted(
        github_get(f"{workflow}/runs?per_page=30")["workflow_runs"],
        key=lambda run: run["run_number"],
        reverse=True,
    )
    main_pushes = [
        index
        for index, run in enumerate(runs)
        if run["head_branch"] == "main" and run["event"] == "push"
    ]
    if len(main_pushes) < 2:
        return False
    current_index, previous_index = main_pushes[:2]
    current, prior = runs[current_index], runs[previous_index]
    if (current["id"], current["head_sha"], current["run_attempt"]) != (
        run_id,
        after,
        1,
    ):
        return False
    if any(
        run["run_number"] != current["run_number"] - offset
        for offset, run in enumerate(runs[current_index : previous_index + 1])
    ):
        return False
    if (prior["head_sha"], prior["conclusion"]) != (before, "success"):
        return False
    attempt = (
        f"repos/{repository}/actions/runs/{prior['id']}/attempts/{prior['run_attempt']}"
    )
    jobs = github_get(f"{attempt}/jobs?per_page=100")["jobs"]
    # Preserve the application rollout when this push supersedes its predecessor.
    return {"deploy_dev", "deploy_production"} <= {
        job["name"] for job in jobs if job["conclusion"] == "success"
    }


def ecr_only_push(repository, before, after, run_id, run_attempt):
    try:
        return ecr_changes_only(before, after) and previous_push_deployed(
            repository, before, after, run_id, run_attempt
        )
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return False


if __name__ == "__main__":
    result = ecr_only_push(
        os.environ["GITHUB_REPOSITORY"],
        os.getenv("PUSH_BEFORE", ""),
        os.environ["GITHUB_SHA"],
        int(os.environ["GITHUB_RUN_ID"]),
        int(os.environ["GITHUB_RUN_ATTEMPT"]),
    )
    print(f"ecr_only={str(result).lower()}")
