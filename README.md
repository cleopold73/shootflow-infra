
# Welcome to your CDK Python project!

This is a blank project for CDK development with Python.

The `cdk.json` file tells the CDK Toolkit how to execute your app.

This project is set up like a standard Python project.  The initialization
process also creates a virtualenv within this project, stored under the `.venv`
directory.  To create the virtualenv it assumes that there is a `python3`
(or `python` for Windows) executable in your path with access to the `venv`
package. If for any reason the automatic creation of the virtualenv fails,
you can create the virtualenv manually.

To manually create a virtualenv on MacOS and Linux:

```
$ python3 -m venv .venv
```

After the init process completes and the virtualenv is created, you can use the following
step to activate your virtualenv.

```
$ source .venv/bin/activate
```

If you are a Windows platform, you would activate the virtualenv like this:

```
% .venv\Scripts\activate.bat
```

Once the virtualenv is activated, you can install the required dependencies.

```
$ pip install -r requirements.txt
```

At this point you can now synthesize the CloudFormation template for this code.

```
$ cdk synth
```

To add additional dependencies, for example other CDK libraries, just add
them to your `setup.py` file and rerun the `pip install -r requirements.txt`
command.

## Useful commands

 * `cdk ls`          list all stacks in the app
 * `cdk synth`       emits the synthesized CloudFormation template
 * `cdk diff`        compare deployed stack with current state
 * `cdk docs`        open CDK documentation

Enjoy!

## Deployment and repository transfer

Deploy through reviewed pull requests and the `Deploy Infrastructure` workflow.
The workflow reconciles the shared ECR stack on a push or manual dispatch from
current `main`. Reconciliation on every eligible run lets the next run pick up
ECR changes from a superseded run. A push also deploys development, then waits
for `cleopold73` (GitHub user ID `4400092`) to approve production in the workflow
issue. An ECR source change accompanied only by its allowlisted tests, docs, and
workflow files skips development and production when both deployments succeeded
on the exact preceding `main` push. Mixed changes and missing deployment evidence
use the usual deployment path. Keep the `production` environment restricted to
the `main` branch.

Before transfer, verify the centralized infrastructure role's approved update
path and live trust for the branch and production environment in both locations.
Deploy the ECR trust through this repository's workflow and verify its live
policy before moving services. Freeze publishing during the transfers and verify
the production approval, ECR publish, and image digest PR through the new owner.
After those checks pass, remove the personal-owner workflow identities and ECR
trust subject through reviewed changes. Before any reverse transfer, verify the
OIDC subject GitHub will issue and stage the exact rollback trust if it differs.
