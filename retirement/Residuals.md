# Shootflow residual cleanup

The repository's deployment identity can operate the CloudFormation stacks.
It has no direct permission to remove retained data, legacy resources or its
own IAM access. The owner authorized a one-time operator exception only for
the inventory in [cleanup.json](cleanup.json). CloudFormation stack deletion
remains exclusive to the workflow. Review the manifest with the private,
read-only inventory and verify the merge, CI result, account, region, exact
resource identities and ownership before acting. Stop on any discrepancy.
Never use prefix or wildcard deletion.

## Order of operations

1. Stop publishing and check for active deployments. Match bucket owner,
   objects, sizes, modification times and incomplete upload IDs against the
   inventory. Check the queues for pending work. The owner explicitly chose
   permanent deletion without backup. Abort only the two approved incomplete
   development uploads. Read back their absence and verify the object list
   is unchanged. Do not log object names.
2. Use the reviewed workflow to delete development and then production as
   described in the [operator procedure](../README.md). Check each deletion
   by its recorded ARN. Verify both tables, the development bucket and all
   eight application functions are gone. Do not touch the registry until
   there are no other image consumers. Delete the registry stack through CI.
3. Match the retained production bucket contents and ECR repository identity
   and digests to the manifest. Delete only the approved objects and images,
   then their empty containers. Require an explicit not-found response
   for each container. Check all stacks for unexpected retention.
4. Match the legacy notification Lambda and its dedicated role to the private
   identity inventory. Verify the old stack is gone and there are no remaining
   consumers. Delete the Lambda and remove its dedicated inline policy.
   Detach the AWS-managed logging policy from that role without modifying the
   policy itself. Delete only the orphaned role and verify absence.
5. Match all 35 dedicated Lambda log group names and creation times to the
   manifest. Confirm their functions are gone, remove only those groups and
   verify absence. Stop if any resource has been replaced.
6. Retire delivery access last. Verify the legacy user has no login, keys,
   group memberships or other attached permissions. Require exactly the
   recorded deployment role and inactive user as the customer policy's only
   attachments, with no permission-boundary uses. Remove those attachments,
   the two dedicated principals, the old policy versions and the customer
   policy. Verify absence and confirm the shared deployment path survives.

Keep the GitHub OIDC provider, shared CDK bootstrap roles, asset buckets,
AWS-managed policies, imported Flickr and OpenAI secrets and all unrelated
resources. No external photo service is part of this operation. If a step
fails after a partial deletion, record what changed, re-inventory what
remains and review the recovery action before retrying. After verification,
retire the temporary workflow and archive the repositories.
