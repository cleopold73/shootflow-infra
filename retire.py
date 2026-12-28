"""One manually approved CloudFormation deletion, run only by the production job."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import yaml

ACCOUNT = "477763023369"
REGION = "us-east-1"
ROLE = f"cdk-hnb659fds-deploy-role-{ACCOUNT}-{REGION}"
REPO = "cleopold73/shootflow-infra"
NAMES = {
    "development": "ShootflowInfraStack-development",
    "production": "ShootflowInfraStack-production",
    "ecr": "ShootflowEcrStack",
}
PINS = json.loads(Path(__file__).with_name("stack-pins.json").read_text())


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def github(path):
    return json.loads(output("gh", "api", f"repos/{REPO}/{path}"))


def verify():
    env = os.environ
    target = env["TARGET"]
    sha = env["GITHUB_SHA"]
    require(
        target in NAMES
        and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
        and env["GITHUB_REPOSITORY"] == REPO
        and env["GITHUB_REPOSITORY_ID"] == "1033483814"
        and env["GITHUB_REPOSITORY_OWNER_ID"] == env["GITHUB_ACTOR_ID"] == "4400092"
        and env["GITHUB_ACTOR"] == env["GITHUB_TRIGGERING_ACTOR"] == "cleopold73"
        and env["GITHUB_RUN_ATTEMPT"] == "1"
        and env["GITHUB_REF"] == "refs/heads/main"
        and env["CONFIRMATION"] == f"DELETE {target} WITHOUT BACKUP"
        and env["APPROVED_SHA"] == sha == output("git", "rev-parse", "HEAD"),
        "Unapproved dispatch",
    )
    require(output("aws", "--version").split()[0] == "aws-cli/2.39.3", "Unexpected CLI")
    require(
        any(
            pr["merged_at"]
            and pr["merge_commit_sha"] == sha
            and pr["base"]["repo"]["id"] == 1033483814
            and pr["base"]["ref"] == "main"
            for pr in github(f"commits/{sha}/pulls")
        ),
        "Expected a merged pull request",
    )
    run = github(
        f"actions/workflows/deploy-infra.yml/runs?branch=main&event=push&head_sha={sha}"
    )["workflow_runs"][0]
    require(
        run["event"] == "push"
        and run["head_branch"] == "main"
        and run["head_sha"] == sha
        and run["conclusion"] == "success"
        and any(
            job["name"] == "validate" and job["conclusion"] == "success"
            for job in github(f"actions/runs/{run['id']}/jobs")["jobs"]
        ),
        "Main validation did not pass",
    )
    require(github("git/ref/heads/main")["object"]["sha"] == sha, "Main advanced")
    return NAMES[target]


def aws(*args):
    result = output("aws", "--region", REGION, "--output", "json", *args)
    return json.loads(result) if result else None


def cfn(name, operation, *args):
    return aws(
        "cloudformation", operation, "--stack-name", PINS[name]["StackId"], *args
    )


def describe(name):
    (stack,) = cfn(name, "describe-stacks")["Stacks"]
    require(
        stack["StackName"] == name and stack["StackId"] == PINS[name]["StackId"],
        "Unexpected stack identity",
    )
    return stack


def verify_live(name):
    pin = PINS[name]
    stack = describe(name)
    for key in ("StackStatus", "RoleARN", "CreationTime", "LastUpdatedTime"):
        require(stack[key] == pin[key], f"{name} changed {key}")
    require(stack["EnableTerminationProtection"] is False, "Protected stack")
    template = cfn(name, "get-template", "--template-stage", "Original")["TemplateBody"]
    if isinstance(template, str):
        template = yaml.safe_load(template)
    data = json.dumps(template, sort_keys=True, separators=(",", ":")).encode()
    require(hashlib.sha256(data).hexdigest() == pin["sha256"], "Unexpected template")


def verify_deleted(name, token=None):
    pin = PINS[name]
    require(describe(name)["StackStatus"] == "DELETE_COMPLETE", f"{name} still present")
    events = cfn(name, "describe-stack-events")["StackEvents"]
    complete = events[0]
    request = complete["ClientRequestToken"]
    require(
        complete["PhysicalResourceId"] == pin["StackId"]
        and complete["ResourceStatus"] == "DELETE_COMPLETE"
        and re.fullmatch(r"retire-[0-9]+", request)
        and (token is None or request == token),
        "Missing confirmed stack deletion",
    )
    # CloudFormation returns newest first. Examine only this deletion, not old updates.
    skipped = []
    for event in events:
        require(event["ClientRequestToken"] == request, "Incomplete deletion history")
        if event["ResourceStatus"] == "DELETE_SKIPPED":
            skipped.append(event["LogicalResourceId"])
        if (
            event["ResourceStatus"] == "DELETE_IN_PROGRESS"
            and event["PhysicalResourceId"] == pin["StackId"]
        ):
            break
    else:
        raise RuntimeError("Missing start of deletion")
    require(sorted(skipped) == pin["retained"], "Unexpected retained resources")
    print(f"{name} deleted by {request}, verified retained resources {skipped}")


def retire():
    name = verify()
    caller = aws("sts", "get-caller-identity")
    require(
        caller["Account"] == ACCOUNT
        and caller["Arn"].startswith(f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLE}/"),
        "Unexpected deployment identity",
    )
    for prior in NAMES.values():
        if prior == name:
            break
        verify_deleted(prior)
    verify_live(name)
    token = f"retire-{os.environ['GITHUB_RUN_ID']}"
    require(verify() == name, "Target changed")
    cfn(
        name,
        "delete-stack",
        "--client-request-token",
        token,
        "--deletion-mode",
        "STANDARD",
    )
    aws(
        "cloudformation",
        "wait",
        "stack-delete-complete",
        "--stack-name",
        PINS[name]["StackId"],
    )
    verify_deleted(name, token)


if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        selected = verify()
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print(
                "stack_ids=" + json.dumps([p["StackId"] for p in PINS.values()]),
                file=out,
            )
            print("target_id=" + PINS[selected]["StackId"], file=out)
    elif sys.argv[1:] == ["delete"]:
        retire()
    else:
        sys.exit("Expected verify or delete")
