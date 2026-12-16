# Proposal

## Why

`IceDepotAdmin` can delete every object version in the archive and change the bucket's lifecycle, versioning and encryption settings. Today the everyday IAM user can switch to that role with its password alone. Anyone who learns that one password can wipe the archive, which may hold people's only copies. The setup page already suggests MFA, but nothing requires it.

## What Changes

- The `IceDepotAdmin` trust policy allows `sts:AssumeRole` only when the caller signed in with MFA (`aws:MultiFactorAuthPresent` is `true`). This covers the everyday user and every other identity in the account.
- The everyday user's own policy gets the same condition on its right to assume `IceDepotAdmin`, as a second lock. Assuming `IceDepotUser` stays as it is, so everyday work (copy, browse, restore) still works without MFA.
- The setup steps (setup page, README) change "Turn on MFA (recommended)" to say MFA is needed for the admin features (delete and bucket settings), and that the person must sign in with MFA (`aws login` again) after turning it on.
- `docs/SPEC.md` section 9 (the `IceDepotAdmin` row) changes to match, since the plan for the role changes.

## Does `aws login` still work?

Yes, when the person signed in with MFA. `aws login` signs in on AWS's own console page, where the MFA code is asked, and its credentials carry that MFA context: a test that switched from an `aws login` session into roles whose trust policies require `aws:MultiFactorAuthPresent` succeeded without asking for a code again ([Classmethod, "aws loginでスイッチロールを試してみる"](https://dev.classmethod.jp/articles/aws-login-switch-role/)). This is not yet tried on our own stack; it is on the manual test list.

The app has no admin screen yet (delete comes in v1.0), so no app code path breaks today. When the admin screens come, the app must explain a refused `IceDepotAdmin` switch ("turn on MFA, then run `aws login` again") instead of showing an error.

Note: MFA context does not pass on from an assumed role (AWS IAM guide, "Secure API access with MFA"), so the condition only works on the first hop, from the signed-in session. That is how the app assumes roles today.

## Existing stacks

A stack deployed from the current template is updated in place, with no data change: in the CloudFormation console, select the stack, Update, "Replace existing template", upload the new template, keep every parameter, including "Use existing value" for the password, tick the IAM acknowledgment, Submit. Only the two IAM policies change. `icedepot setup aws` does not overwrite an older saved template, so save the new one under another name or download it from the setup page.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `aws-setup-stack`: new requirements: `IceDepotAdmin` needs MFA, and the setup page says so.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml`: the `IceDepotAdmin` trust policy and the everyday user's policy.
- `src/icedepot/setup_guide.py` and the README setup section: the MFA step.
- Template tests in `tests/unit/setup_stack/`.
- `docs/SPEC.md` section 9.
- No new dependency. Safety rules unchanged; this strengthens rule 3.
