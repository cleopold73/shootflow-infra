from aws_cdk import App
from aws_cdk.assertions import Template

from shootflow_infra.ecr_stack import ShootflowEcrStack


def test_ecr_role_trusts_only_services_main_in_either_transfer_location():
    template = Template.from_stack(ShootflowEcrStack(App(), "ShootflowEcrStack"))

    roles = template.find_resources("AWS::IAM::Role")
    assert len(roles) == 1
    statements = next(iter(roles.values()))["Properties"]["AssumeRolePolicyDocument"][
        "Statement"
    ]
    assert len(statements) == 1
    statement = statements[0]
    assert statement["Action"] == "sts:AssumeRoleWithWebIdentity"
    assert statement["Effect"] == "Allow"
    assert statement["Condition"] == {
        "StringEquals": {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            "token.actions.githubusercontent.com:sub": [
                "repo:cleopold73/shootflow-services:ref:refs/heads/main",
                "repo:cleopold73-labs@374459478/shootflow-services@1033483821:ref:refs/heads/main",
            ],
        },
    }
