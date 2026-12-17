# Proposal

## Why

`docs/SPEC.md` plans a 90-day sign-in for M1 (4.6, 10.1, 14, 24). Since 2026-12-14 an IAM user's `aws login` sessions can last from 1 hour to 90 days (the user's **Sign-in duration**, `MaxSigninSessionDuration` on its login profile; console sessions are not affected). With the everyday IceDepot user at 90 days, the person signs in a few times a year instead of every 12 hours. A 90-day session must not keep admin open for 90 days, so `IceDepotAdmin` also gets an MFA-age limit: admin still needs a sign-in with MFA in the last 12 hours.

## What Changes

- **Sign-in duration step.** CloudFormation cannot set the sign-in duration: `AWS::IAM::User` `LoginProfile` has only `Password` and `PasswordResetRequired` (CloudFormation template reference and the cfn-lint 1.63 schema, checked 2026-12-17; the IAM API and boto3 have `MaxSigninSessionDuration`). So, as `docs/SPEC.md` 10.1 plans for this case, the setup steps (setup page and `icedepot setup aws`) get one new console step, done as root right after the stack is created and before signing out of root: IAM, **Users**, the IceDepot user, **Edit** in the **Summary** section, **Sign-in duration** 90 days, **Save changes**. The step says what it changes, that console sign-ins are not affected, that it applies only to sign-ins made after the change, the risk of a long session file on the computer, and that it can be skipped (sign-ins then last 12 hours).
- **MFA age on `IceDepotAdmin`.** The trust policy keeps `aws:MultiFactorAuthPresent` equal to `true` and adds `aws:MultiFactorAuthAge` below 43,200 seconds (12 hours). A session whose MFA sign-in is older, or that has no MFA age, is refused. `IceDepotUser` keeps no MFA condition, so everyday work goes on for the whole 90 days.
- **MFA step.** The setup step on MFA says admin features need a sign-in with MFA in the last 12 hours, so the person runs `aws login` again before using them.
- **Docs.** `README.md` and `docs/aws-access.md` describe the sign-in duration step, the 90-day session, the 12-hour admin rule and the risk. `docs/SPEC.md` 10.1 records that CloudFormation has no property for the duration, so it is a console step, and that the MFA-age limit is 12 hours.

## Not in this piece

- A refused switch to `IceDepotAdmin` in the app: there are no admin screens yet. When they come, a refused switch must tell the person to sign in again with MFA (10.1).
- Showing when the sign-in ends on the home page or in `icedepot status`.
- Setting the duration from the app or from the stack with a custom resource: the app never changes IAM (it never deploys the stack), and the everyday user has no right to change its own login profile.
- Real-account tests (10.1): whether `aws login` sessions carry the MFA age, and whether a copied session file works on another computer. If `aws login` sessions carry no MFA age, the new condition refuses admin to every `aws login` session until this is fixed; there are no admin screens yet, and the console role switch is not affected.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `aws-setup-stack`: new sign-in duration step in the setup steps; `IceDepotAdmin` trust policy gets the MFA-age limit; the MFA step mentions the 12-hour rule.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml` (one condition on the `IceDepotAdmin` trust policy), `src/icedepot/setup_guide.py` (new step, MFA step text). Tests in `tests/unit/setup_stack/test_template.py`, `tests/unit/web/test_setup_page.py` and `tests/unit/test_cli_setup_status.py`. Docs: `README.md`, `docs/aws-access.md`, `docs/SPEC.md` (10.1).
- People who already deployed the stack update it with the new template to get the MFA-age limit, then do the sign-in duration step and run `aws login` again.
- No new dependency. No new AWS permission: the new step is done as root in the console. The everyday user's rights do not change.
- Safety rules: 1 to 5 hold. IceDepot still never asks for, shows or stores a secret; the longer session lives in the AWS CLI's own files, as before.
- Cost: none.
