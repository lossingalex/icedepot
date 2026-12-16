# Design

## Context

`main` has the local app from m0-local-app: the `icedepot` command, a hardened FastAPI server on 127.0.0.1, and a home page. Nothing talks to AWS yet: `core/` and `integrations/` are empty, and boto3 is only a test dependency through moto.

The plan is `docs/SPEC.md`:
- section 9 and 9.1: the stack, and getting the template;
- section 10.1: sign-in;
- section 4.6: the health check;
- section 6: `core/auth`, `core/storage`, platformdirs;
- section 20: the safety rules and the build-time checks;
- section 17, open question 11: whether IceDepot may run the browser sign-in itself.

What the installed botocore 1.45.1 already does:
- `LoginProvider` reads an `aws login` session from the token cache named by `login_session` in the profile.
- It refreshes that session with a DPoP-signed `signin:CreateOAuth2Token` call, which needs `awscrt`.

The first, browser, step lives in the AWS CLI, which is open source on GitHub.

## Goals / Non-Goals

**Goals:**
- The setup stack from section 9, valid and tested without a real account.
- A person who is not technical can deploy it from the console with the steps IceDepot shows, with root used once.
- IceDepot finds the sign-in session, shows who is signed in, and does every bucket call through `IceDepotUser`.
- A read-only bucket health check on the home page and in `icedepot status`.
- A clear answer to open question 11.

**Non-Goals:**
- Archiving, thumbnails, the catalog and restores (M1 and later). The stack's restore notification is created now, because section 9 puts it in the stack, but nothing uses it yet.
- Identity Center and device-code sign-in (v0.4).
- The first alpha on PyPI (batch 3).
- Any call to a real AWS account from a Claude Code session.

## Decisions

**1. Open question 11 first, then the sign-in path.**
- **Task 1 is a short investigation, written up in the PR.** It reads the AWS CLI's `aws login` source on GitHub and botocore, and the AWS documentation where the network allows it. It answers two things: whether a third-party app may run the same browser flow and with which client ID, and which permissions the IAM user needs (`signin:AuthorizeOAuth2Access`, `signin:CreateOAuth2Token`, or a managed policy).
- **This change always builds the `aws login` path:** IceDepot reads the session that `aws login` leaves, through boto3 with the CRT extra.
- **If AWS allows the built-in flow,** IceDepot's own "Sign in with AWS" button is a separate next change, so this one stays a reviewable size.
- **If AWS does not allow it,** the M0 exit criterion needs one terminal step (`aws login`), and the PR says so for the maintainer to decide.
- **Decision for the maintainer:** accept this split, or ask to build the button in this change once task 1 says yes.

**2. The app never deploys the stack (this changes section 9.1).**
- The stack needs the console password, and safety rule 4 forbids the app from asking for an AWS secret.
- So `icedepot setup aws` saves the template to a file and prints the console steps. The person types the password only on AWS's CloudFormation page.
- `docs/SPEC.md` 9, 9.1 and 20 are updated to match.
- **Alternative considered:** deploying with a password prompt. Rejected, because it breaks rule 4.

**3. Names are fixed, so the app needs no CloudFormation permissions.**
- The bucket is `icedepot-<account-id>-<region>`. The roles are `arn:aws:iam::<account-id>:role/IceDepotUser` and `.../IceDepotAdmin`.
- The account comes from `GetCallerIdentity`.
- The region comes from `config.toml`, else the AWS profile's region, else `us-east-1`.
- The setup page says to deploy the stack in the region the person wants, and `icedepot setup aws --region` saves it in `config.toml`.
- The everyday user therefore needs no `cloudformation:Describe*` rights.

**4. Session handling (`core/auth`).**
- **Sign-in session:** `boto3.Session()` with the default chain, then `sts:GetCallerIdentity`.
- **Root:** an ARN ending in `:root` gets the banner, and no bucket work is done.
- **Everyday credentials:**
  - `sts:AssumeRole` into `IceDepotUser`, session name `icedepot`, 1 hour;
  - wrapped in botocore's refreshable credentials and kept only in the server process memory;
  - never shown, logged or sent to the browser.
- **Timeouts:** every AWS client uses a short connect timeout (5 s) and standard retries (2 attempts). Offline, the home page still loads quickly and says AWS cannot be reached.
- **No session or no role:** clear states with plain steps, never a stack trace.

**5. Health check (`core/health`).**
- **Pure functions** that take an S3 client and the bucket name, and return a list of results (`id`, `title`, `status` OK/Warning/Problem, `advice`).
- **Read-only calls:** HeadBucket, GetBucketLocation, GetPublicAccessBlock, GetBucketEncryption, GetBucketOwnershipControls, GetBucketVersioning, GetBucketLifecycleConfiguration, GetBucketNotificationConfiguration.
- **Errors:** a denied or failed call gives Warning with the reason, and the other checks still run.
- **Role rights:** `IceDepotUser` gets exactly these bucket-level read rights in the template.
- **Lifecycle:** checked by rule ID against the rules the template creates.

**6. Config (`core/config`).**
- A small `config.toml` in `platformdirs.user_data_dir("IceDepot")`, read with `tomllib`.
- It holds the region, plus the account ID once known.
- It is written by a tiny writer for these flat string keys, so no new TOML-writing dependency is needed.
- Tests point the folder at `tmp_path`, as `conftest.py` already does for AWS config.

**7. The template.**
- **Hand-written YAML.** The bucket name is built with `!Sub icedepot-${AWS::AccountId}-${AWS::Region}`, so the notification, function and topic policy refer to it without a circular dependency (section 9 note).
- **Lambda:** Python, inline, small, with an idempotent summary per basket file under `_restores/`.
- **Parameters:** `OwnerEmail`, `BudgetAmount` (default 5), `UserName` (default `icedepot`) and `ConsolePassword` (NoEcho, MinLength 14).
- **Outputs:** the bucket name, the role ARNs and the user name. Never the password.

**8. Pages and commands.**
- **Home page:** shows the sign-in state, the banner when needed, and the health results.
- **`GET /setup`:** the console steps with AWS's button names, plus `GET /setup/icedepot-setup.yaml` served as an attachment.
- All pages are GET-only, with no forms. There is no CSRF surface yet.
- **CLI:** `icedepot setup aws [--region R] [--output PATH]` (writes the template without overwriting, and saves the region), and `icedepot status` (exit status 0 or 1).

**9. Tests.**
- **Template:**
  - `cfn-lint` runs in the test suite;
  - policy tests read the template YAML through cfn-lint's decoder and check: no delete on `data/` for `IceDepotUser`, only the allowed actions for the IAM user, no access key resource, no password in outputs, and Block Public Access on.
  - Deploying the template in moto's CloudFormation is attempted. Resources moto cannot model (for example Budgets) are covered by the YAML tests, and the gap is noted.
- **Code:** auth, health and config are tested against moto (S3, STS, IAM) and `tmp_path`, with every health scenario built by changing a moto bucket.
- **Web:** web and CLI tests replace the AWS layer with fakes.
- **Coverage:** with the first real core modules, the 85% `core/` coverage gate from `pyproject.toml`'s comment is turned on.
- **Real bucket:** one `aws`-marked smoke test runs the health check against `ICEDEPOT_TEST_BUCKET`. It runs only on the maintainer's machine.
- **Safety test:** a test asserts that `core/health` calls only `Get*`, `Head*` and `List*` operations.

**New dependencies, and why:**
- `boto3[crt]` (Apache-2.0): AWS calls, `aws login` sessions and, later, CRC64NVME checksums.
- `platformdirs` (MIT): the app data folder on each OS.
- Dev: `cfn-lint` (MIT-0) checks the template.
- Dev: moto extras for STS, IAM and CloudFormation.

### Review fixes (2026-12-16)

Two reviews of the pull request led to these changes:
- **Unreadable settings:** a broken `config.toml` or a missing `AWS_PROFILE` gives "not signed in" with a plain cause, never a stack trace. `icedepot setup aws` checks the region and the settings before it writes anything.
- **Bucket in another account:** every S3 call names the expected owner (`ExpectedBucketOwner`, added by a client hook in `auth.Connection.client` and passed explicitly by the health check), and every S3 statement of the roles and the restore function has an `aws:ResourceAccount` condition.
- **Sign-in rights:** the everyday user gets AWS's managed `SignInLocalDevelopmentAccess` policy (as recorded in moto's copy of the managed policies: `signin:AuthorizeOAuth2Access` and `signin:CreateOAuth2Token` on `oauth2/public-client/*`) instead of a guessed ARN. To confirm on a real account.
- **MFA:** `CreateVirtualMFADevice` and `DeleteVirtualMFADevice` on `mfa/*`, because the console lets people name the device freely; a device still assigned to a user cannot be deleted. `DeactivateMFADevice` added on the user's own ARN.
- **No IAM rule on `If-None-Match` for `data/`:** recorded as a decision in `docs/SPEC.md` section 18. A Deny without `s3:if-none-match` would likely also block multipart upload parts. Versioning, the app's conditional writes and the delete Deny protect originals.
- **Restore function:** baskets with a "sent" marker are skipped before any HeadObject. The time limit for big baskets is open question 12 for M1.
- **Template already saved:** `icedepot setup aws` accepts an existing file that is byte-for-byte the bundled template, so `--region` can be run again; any other file is still refused.

## Risks / Trade-offs

- [AWS may not allow the built-in browser flow] → The `aws login` path works either way. The M0 exit criterion may need one terminal step; the PR says so.
- [`aws login` needs AWS CLI 2.32+ and the CRT extra] → The setup page names the version. `boto3[crt]` is a runtime dependency, and a test checks that `awscrt` imports.
- [moto may not model every resource in the template] → YAML policy tests and cfn-lint cover the rest. The maintainer's manual check on a real account is the final proof.
- [The health check needs bucket-level read rights] → They are added to `IceDepotUser` explicitly. They read configuration only, so no data is exposed.
- [Region mismatch: the stack is deployed in another region than the app expects] → The bucket check reports Problem with "IceDepot looks in <region>; run `icedepot setup aws --region <yours>`".
- [Restore function time limit with very large baskets] → Sent baskets are skipped first; open question 12 in `docs/SPEC.md` for M1.
- [The `SignInLocalDevelopmentAccess` policy and the MFA rights are untested on a real account] → They are on the maintainer's real-account checklist.
