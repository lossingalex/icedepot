# Proposal

## Why

`IceDepotAdmin` can delete every object version in the archive and change the bucket's lifecycle, versioning and encryption settings. Today the everyday IAM user can switch to that role with its password alone. Anyone who learns that one password can wipe the archive, which may hold people's only copies. The setup page already suggests MFA, but nothing requires it.

## What Changes

- The `IceDepotAdmin` trust policy allows `sts:AssumeRole` only when the caller signed in with MFA (`aws:MultiFactorAuthPresent` is `true`). This covers the everyday user and every other identity in the account.
- Only the `IceDepotAdmin` trust policy changes. The everyday user's own policy is not touched, so updating an existing stack does not touch the IAM user or its password. Assuming `IceDepotUser` stays as it is, so everyday work (copy, browse, restore) still works without MFA.
- **Who can use admin, plainly:** an IAM user in the account who signed in with MFA, through `aws login`. Identity Center users (`aws sso login`) cannot: their sessions carry no `aws:MultiFactorAuthPresent` key, and a role reached through Identity Center is already one hop, where MFA does not carry over. They keep `IceDepotUser`. Admin for Identity Center users is a gap to close with the v0.4 Identity Center sign-in. This narrows who can use admin and needs the maintainer's OK.
- The setup steps (setup page, README) change "Turn on MFA (recommended)" to say MFA is needed for the admin features (delete and bucket settings), and that the person must sign in with MFA (`aws login` again) after turning it on.
- `docs/SPEC.md` changes to match, since the plan for the role changes: section 9 (the `IceDepotAdmin` row: assumable only by an IAM user signed in with MFA) and section 10.1 (`aws sso login` sessions get `IceDepotUser` only; admin through Identity Center waits for v0.4).

## Does `aws login` still work?

Yes, when the person signed in with MFA. `aws login` signs in on AWS's own console page, where the MFA code is asked, and its credentials carry that MFA context: a test that switched from an `aws login` session into roles whose trust policies require `aws:MultiFactorAuthPresent` succeeded without asking for a code again ([Classmethod, "aws loginでスイッチロールを試してみる"](https://dev.classmethod.jp/articles/aws-login-switch-role/)). This is not yet tried on our own stack; it is on the manual test list.

The app has no admin screen yet (delete comes in v1.0), so no app code path breaks today. When the admin screens come, the app must explain a refused `IceDepotAdmin` switch ("turn on MFA, then run `aws login` again") instead of showing an error.

Note: MFA context does not pass on from an assumed role (AWS IAM guide, "Secure API access with MFA"), so the condition only works on the first hop, from the signed-in session. That is how the app assumes roles today.

## Existing stacks

A stack deployed from the current template is updated in place, with no data change: in the CloudFormation console, select the stack, Update, "Replace existing template", upload the new template, keep every parameter, including "Use existing value" for the password, tick the IAM acknowledgment, Submit. Only the `IceDepotAdmin` trust policy changes; the everyday user and its password are not touched. `icedepot setup aws` does not overwrite an older saved template, so save the new one under another name or download it from the setup page.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `aws-setup-stack`: new requirements: `IceDepotAdmin` needs MFA, and the setup page says so.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml`: the `IceDepotAdmin` trust policy.
- `src/icedepot/setup_guide.py` and the README setup section: the MFA step.
- Template tests in `tests/unit/setup_stack/`.
- `docs/SPEC.md` sections 9 and 10.1.
- No new dependency. Safety rules unchanged; this strengthens rule 3.
