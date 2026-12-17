# Proposal

## Why

`m1-90-day-sign-in` added a console step, done as root after the stack is created, to set the IceDepot user's **Sign-in duration** to 90 days, because CloudFormation has no property for it. A manual step is easy to miss, and nothing told the person whether it was done. The IAM API can set it (`UpdateLoginProfile` with `MaxSigninSessionDuration`, 3,600 to 7,776,000 seconds), without root, once per user. So the setup stack can set it itself, and the app can read it back (`GetLoginProfile`, which the everyday user may already call on itself) and say when it is short.

## What Changes

- **The stack sets the sign-in duration.** A new template parameter `SignInDays` (default 90, 0 to 90). When it is not 0, a small custom resource (an inline Python Lambda function) calls `UpdateLoginProfile` on the IceDepot user with `MaxSigninSessionDuration` = days x 86,400, when the stack is created and whenever the parameter or the user name changes on a stack update. Updating an older stack with the new template adds the resource, so the duration is set then too. `SignInDays` 0 turns it off: the stack does not set the duration, and when an earlier value was set by the stack, it is cleared (`ResetMaxSigninSessionDuration`), so AWS's default of 12 hours applies again.
- **The function adds the new parameters itself.** The Lambda runtime's own boto3 may not know `MaxSigninSessionDuration` or `ResetMaxSigninSessionDuration` yet, so the function adds them to the signed `UpdateLoginProfile` request after boto3 checks the parameters. botocore still signs and sends it as usual.
- **Least rights.** The function's role may only call `iam:UpdateLoginProfile` on that one user (plus AWS's basic Lambda logging policy). The everyday user still cannot change its own login profile.
- **Never blocks the setup.** If the call fails (for example an AWS region that does not support it yet), the function still reports success to CloudFormation, so the archive setup finishes. The stack output `SignInDuration` says "90 days" or "Not set" with the error code, and the app shows the real value.
- **The app shows the duration.** `icedepot status` and the home page show how long an `aws login` sign-in lasts for the signed-in IAM user: the set value, or "12 hours (AWS's default)" when none is set. When it is shorter than 7 days, they say how to make it longer: update the `icedepot` stack with the latest template (`SignInDays` 90), or set it in the IAM console (the steps in `docs/aws-access.md`), then run `aws login` again. When it cannot be read (not an IAM user, no right, offline), nothing is shown and nothing fails.
- **Setup steps and docs.** The root console step is removed. The form step names the new `SignInDays` field, what it does and the risk of a long sign-in (moved from the removed step). `README.md` and `docs/aws-access.md` drop the manual step from the setup; the console steps stay in `docs/aws-access.md` as the fallback for older setups or when the output says "Not set". `docs/SPEC.md` 9 and 10.1 record that the stack now sets it.

## Not in this piece

- Showing when the current sign-in ends (the AWS CLI's cache file is not read).
- The refused switch to `IceDepotAdmin` in the app (no admin screens yet).
- Real-account tests: the function and the stack are tested against fakes and moto only. The maintainer checks once on a real account that the stack sets 90 days (IAM, Users, the user, Sign-in duration) and that the output says "90 days".

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `aws-setup-stack`: the stack sets the sign-in duration through a custom resource with a `SignInDays` parameter; the root console step is replaced by that form field; the step text explains it.
- `aws-sign-in`: the home page and `icedepot status` show the sign-in duration and how to make a short one longer.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml`: parameter `SignInDays`, condition, function role, inline function, custom resource, output. `src/icedepot/setup_guide.py`: steps. New `src/icedepot/core/sign_in.py`; `core/auth.py` keeps the sign-in session (never shown) so `GetLoginProfile` is called with it; `core/status.py`, `cli/main.py` and `web/templates/home.html` show the result.
- Tests: template (rights, parameter, resources, cfn-lint), the inline function run against a fake IAM endpoint (request body, retries, delete, failure, response sent to CloudFormation), moto deploy with `SignInDays` 0, core `sign_in`, status, CLI and home page.
- Docs: `README.md`, `docs/aws-access.md`, `docs/SPEC.md`.
- People who set up before: update the `icedepot` stack with the new template (keep `SignInDays` 90), then run `aws login` again.
- No new Python dependency. New AWS resources in the stack: one Lambda function and its role (no cost at this use: one call per deploy or update). New AWS permission: `iam:UpdateLoginProfile` on the IceDepot user, for that function only. The app makes one more read call (`iam:GetLoginProfile`, already allowed).
- Safety rules 1 to 5 hold: nothing local is touched, nothing under `data/` is written, no secret is asked for, shown or stored (the login profile read has no password), and the new calls go only to AWS endpoints.
