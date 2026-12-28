# Shootflow infrastructure archive

Shootflow used this repository to provision its development and production
application stacks and its container registry. This branch preserves the
project record. The deployment and retirement workflow definitions and
supporting code are available through Git history.

- [Original CDK application and deployment configuration](https://github.com/cleopold73/shootflow-infra/tree/3386de4d9787f2e2c21483f52915d4ab17b67b84)
- [Reviewed retirement snapshot](https://github.com/cleopold73/shootflow-infra/tree/b26e52de53e6ba9ad6704d571d59e7f578b1b25b), including the one-stack workflow and the [separate residual cleanup procedure](https://github.com/cleopold73/shootflow-infra/blob/b26e52de53e6ba9ad6704d571d59e7f578b1b25b/retirement/Residuals.md)

The owner authorized retirement of the CloudFormation stacks in this order.

1. [Development retirement run](https://github.com/cleopold73/shootflow-infra/actions/runs/52205072887)
2. [Production retirement run](https://github.com/cleopold73/shootflow-infra/actions/runs/52205989335)
3. [ECR retirement run](https://github.com/cleopold73/shootflow-infra/actions/runs/52206728444)

All three stack deletions succeeded. Follow-up checks confirmed removal of
the retained storage and images, the orphaned notification function and role,
and all 35 Shootflow log groups. The dedicated delivery role, unused IAM user
and their policy were removed last. Shared IAM, CDK bootstrap resources and
imported secrets were left in place. No data backup was taken.
