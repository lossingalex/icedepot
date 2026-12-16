# Tasks

## 1. Open question 11

- [x] 1.1 Read the AWS CLI's `aws login` source on GitHub, botocore's `LoginProvider`, and the AWS documentation where reachable. Write up in the PR: whether a third-party app may run the browser flow and with which client ID, which permissions the IAM user needs, and the minimum AWS CLI and awscrt versions. Verify each claim has a source link or a file and line

## 2. Dependencies and config

- [x] 2.1 Add `boto3[crt]` and `platformdirs` as runtime dependencies, and `cfn-lint` plus the moto extras for STS, IAM and CloudFormation to the dev group, each with its reason in this change. Verify `uv sync --locked`, the license check, and that `awscrt` imports
- [x] 2.2 Write `core/config` (app data folder through platformdirs, `config.toml` read with tomllib, a small writer for flat string keys) with tests in `tmp_path`, and verify no test touches the real app data folder

## 3. Setup template

- [x] 3.1 Write `src/icedepot/aws/icedepot-setup.yaml` per section 9 and the `aws-setup-stack` spec: bucket and settings, lifecycle rules, restore notification (inline Lambda, SNS, email), both roles (with the bucket-level read rights for the health check), the everyday IAM user, the Budget, parameters and outputs. Verify `cfn-lint` reports no errors, from a test
- [x] 3.2 Write the template tests: no delete on `data/` for `IceDepotUser`; only the allowed actions for the IAM user; no access key; NoEcho password with MinLength 14 and no default; `PasswordResetRequired: true`; no password in outputs; Block Public Access, encryption, ownership and versioning set; lifecycle rules as specified. Try a moto CloudFormation deploy, note any resource moto cannot model, and verify the tests pass
- [x] 3.3 Verify the wheel contains `icedepot/aws/icedepot-setup.yaml`

## 4. Sign-in and health

- [x] 4.1 Write `core/auth`: session from the boto3 chain, `GetCallerIdentity`, root detection, AssumeRole into `IceDepotUser` with refreshable credentials in memory, short timeouts, and clear states (no session, root, setup missing, offline). Test against moto and with fakes, and verify no secret appears in any repr, log or error message
- [x] 4.2 Write `core/health`: the seven read-only checks with OK, Warning and Problem results and plain advice. Test every scenario on a moto bucket, plus a test that only `Get*`, `Head*` and `List*` calls are made. Turn on the 85% `core/` coverage gate, and verify it passes
- [x] 4.3 Add the `aws`-marked smoke test for the health check against `ICEDEPOT_TEST_BUCKET`, and verify it is skipped when the variable is unset

## 5. Pages and commands

- [x] 5.1 Home page: sign-in state, root banner, health results, link to the setup page; and the "AWS cannot be reached" state. Test with a faked AWS layer, and verify that the security tests, the no-script test and the no-external-URL test still pass
- [x] 5.2 Setup page `/setup` with the console steps and the template download at `/setup/icedepot-setup.yaml` (attachment, identical bytes). Test both, behind the launch token like every page
- [x] 5.3 CLI: `icedepot setup aws [--region] [--output]` (never overwrites; saves the region; no AWS call, no password) and `icedepot status` (exit 0 or 1). Test with CliRunner and fakes, and verify `--help` lists both

## 6. Plan and docs

- [x] 6.1 Update `docs/SPEC.md` sections 9, 9.1 and 20 so that `icedepot setup aws` saves the template instead of deploying it (safety rule 4), and section 17 question 11 with the finding from task 1. Update README (sign-in and setup in a few lines), CONTRIBUTING if needed, and the CHANGELOG. Verify no section contradicts another

## 7. Integration check

- [x] 7.1 Push and open the pull request with a short manual checklist for the maintainer's real-account test (deploy the stack from the console as root, sign out, sign in as the new user, change the password, `aws login`, `uv run icedepot`, all health checks OK). Verify CI is green and, in a fresh clone, that `uv sync --locked`, `uv run poe check` and `openspec validate --all --strict` pass. No real AWS account is used from this session
