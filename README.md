# Retire Shootflow infrastructure

This repository is retiring three CloudFormation stacks in account `477763023369`,
region `us-east-1`. Pull requests and pushes to main only test and synthesize.
Never redeploy the CDK application or rerun an old deployment workflow.

## Operator procedure

1. Complete independent review and merge the retirement PR. Wait for the main
   push to pass validation. Confirm all other deployment and image publishing
   paths are idle, writers have stopped and incomplete development multipart
   uploads have been cleared. Check the production environment allows only main.
2. As the repository owner, manually run **Retire Shootflow stacks** on main.
   Supply the reviewed full merge SHA and the exact confirmation shown below.
   This authorizes permanent data loss without a backup.
3. Run one row at a time. Wait for success, inspect deletion events and verify
   the retained resources before authorizing the next row.

| Target | Confirmation | Effect |
| --- | --- | --- |
| development | `DELETE development WITHOUT BACKUP` | Deletes the application, DynamoDB table, uploads and bucket. Retains four log groups. |
| production | `DELETE production WITHOUT BACKUP` | Deletes the application and DynamoDB table. Retains the bucket with uploads and four log groups. |
| ecr | `DELETE ecr WITHOUT BACKUP` | Removes the ECR stack and its publishing role. Retains the repository and images. |

The job checks merge provenance and main validation again immediately before
deletion. It uses the existing Shootflow OIDC and regional CDK deployment roles
with temporary session limits. CloudFormation keeps its existing execution role.
The job checks each selected stack against the original template, identity and
timestamps in `stack-pins.json` and verifies prior deletions by stack ARN and
retention events. It never forces a delete or changes termination protection.

If a run fails or times out, inspect the exact stack ARN and events before doing
anything else. A deletion may still be running. Never rerun a job or bypass a
failed check. Resolve any changed state through a separately reviewed PR.
The CDK sources remain only for comparison during partial-deletion recovery.
Remove them and this temporary workflow once all three deletions and the
separate cleanup of retained and orphaned Shootflow resources are verified.
Follow [the residual cleanup procedure](retirement/Residuals.md) for the
[separate inventory](retirement/cleanup.json). Preserve shared IAM resources,
CDK bootstrap resources and external secrets.
