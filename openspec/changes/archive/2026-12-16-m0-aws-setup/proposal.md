# Proposal

## Why

Batch 2 of M0. IceDepot now starts and serves a page, but it cannot reach AWS. The plan merged in m0-aws-access-plan (`docs/SPEC.md` sections 9, 9.1, 10.1 and 23) says how a person who is not technical gets from a fresh AWS account to a healthy archive bucket:
- root approves one setup stack, once;
- the stack creates the everyday sign-in user;
- sign-in happens in the browser, with no access key;
- the app checks the bucket's health.

This change builds that, up to the M0 exit criterion "a fresh Mac goes from a fresh AWS account to a healthy bucket in under 15 minutes". The first alpha on PyPI (batch 3) is not part of it.

## What Changes

- **Setup stack:** `src/icedepot/aws/icedepot-setup.yaml`, exactly as section 9 describes it:
  - the bucket with Block Public Access, SSE-S3, bucket owner enforced and versioning;
  - the lifecycle rules;
  - the restore-completed notification (small inline Lambda function, SNS topic, email subscription);
  - the `IceDepotUser` and `IceDepotAdmin` roles;
  - the everyday IAM user (`UserName` parameter, default `icedepot`; typed NoEcho `ConsolePassword`; forced change at first sign-in; no access keys);
  - the AWS Budget with an email alert;
  - parameters for region, owner email, budget, user name and password.
- **Getting the template (9.1):**
  - a setup page with a "Download the setup template" button, plus step-by-step console instructions (Create stack, Upload a template file, the IAM box to tick, sign out of root, sign in as the new user, change the password, MFA suggested);
  - `icedepot setup aws` saves the template to a file and prints the same steps. **Change from the plan:** section 9.1 says this command deploys the stack, but the stack needs the console password, and safety rule 4 forbids the app from asking for an AWS secret. So the app never deploys the stack; the person types the password only on AWS's own page. `docs/SPEC.md` 9 and 9.1 are updated in this change.
- **Sign-in (10.1):**
  - IceDepot finds the person's AWS session through the boto3 chain, including `aws login` sessions (`boto3[crt]`);
  - it shows who is signed in, then works only through the `IceDepotUser` role;
  - a root session gets the banner and is never used for archive work;
  - with no session, the page explains the steps.
  - **First task:** find out whether IceDepot may run the `aws login` browser flow itself (open question 11). This change builds the `aws login` path and records the finding. If AWS allows the built-in flow, it becomes its own next change.
- **Bucket health check** (4.6), shown on the home page and by `icedepot status`. It checks that:
  - the bucket exists in the expected region;
  - all four Block Public Access settings are on;
  - default encryption is on;
  - object ownership is "bucket owner enforced";
  - versioning is on;
  - the lifecycle rules are there;
  - the restore notification is there.
  Each check is OK, Warning or Problem, with one plain sentence on what to do.
- **Local settings:** region and account are remembered in `config.toml` in the app data folder (platformdirs). No credentials are ever stored.
- **New dependencies:**
  - `boto3[crt]` (Apache-2.0): AWS calls and `aws login` sessions.
  - `platformdirs` (MIT): the app data folder.
  - Dev only: `cfn-lint` (MIT-0), to check the template, and `moto`'s CloudFormation, IAM, STS, SNS and Lambda extras, for tests.

## Capabilities

### New Capabilities
- `aws-setup-stack`: what the setup template creates and how a person gets and deploys it.
- `aws-sign-in`: how IceDepot finds the AWS session, who it shows as signed in, and how it limits itself to the IceDepot roles.
- `bucket-health`: the health checks, their results and where they are shown.

### Modified Capabilities
- `local-web-server`: "No outside network calls" becomes "network calls only to AWS endpoints, from the server process" (safety rule 5). Pages still load nothing from outside the app.
- `home-page`: the home page shows the sign-in state and the bucket health instead of "not connected to AWS yet".
- `command-line`: new commands `icedepot setup aws` and `icedepot status`.

## Impact

- New code in `core/auth`, `core/storage` (health checks only), `core/config`, the web setup and home pages, and the CLI.
- New file `src/icedepot/aws/icedepot-setup.yaml`.
- `docs/SPEC.md` sections 9, 9.1 and 20: `icedepot setup aws` saves the template instead of deploying it.
- Tests:
  - everything runs against moto and temporary folders;
  - an `aws`-marked smoke test runs only when the maintainer sets `ICEDEPOT_TEST_BUCKET`;
  - no session of Claude Code touches a real AWS account.
- The real end-to-end check (fresh account, stack, sign-in, healthy bucket) is done by the maintainer by hand, with a short checklist in the PR.
- **Safety:**
  - no local file is touched;
  - no object under `data/` is written or deleted;
  - the app never asks for, shows, logs or stores AWS secrets;
  - network calls go to AWS endpoints only.
