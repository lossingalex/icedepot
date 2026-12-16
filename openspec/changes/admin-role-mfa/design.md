# Design

## Context

See proposal.md. Both roles trust the everyday user's ARN and the account root ARN (`arn:aws:iam::<account>:root`, which means any identity in the account that has `sts:AssumeRole` rights). The app assumes roles directly from the signed-in session (`core/auth.py`), never role to role.

## Decisions

- **Condition on the trust policy:** `Bool: {aws:MultiFactorAuthPresent: "true"}` on the `IceDepotAdmin` statement. The trust policy is the one place that covers every caller, the everyday user and other identities in the account. `Bool` and not `BoolIfExists`: a missing key (long-term access keys) must be refused too.
- **Trust policy only, no second lock in the everyday user's policy:** a second lock would change the IAM user's inline policy, and an update of the IAM user resource risks touching its `LoginProfile` (the first password). With the trust policy alone, an existing stack's update changes only the `IceDepotAdmin` role. The trust policy already applies to every caller, so the second lock adds little.
- **Identity Center users get no admin:** `aws:MultiFactorAuthPresent` is absent for federated sessions, and `Bool` refuses a missing key. Accepted for now; the v0.4 Identity Center sign-in must give admin another way (for example a permission set that requires MFA at the Identity Center sign-in, with its own admin role).
- **`IceDepotUser` without MFA:** everyday work stays possible right after the first sign-in, before MFA is set up, and the role cannot delete originals.
- **No `aws:MultiFactorAuthAge` limit:** `aws login` sessions refresh for up to 12 hours; a short age limit would refuse admin mid-session in a way the person cannot see. The app's own confirmation step guards each delete. Can be added later.

## Risks / Trade-offs

- [`aws login` credentials might not carry MFA context on some setups] → Found working in a published test; the manual real-account test checks it on our stack before merge of the apply.
- [A person without MFA cannot reach admin] → Intended. The setup page says so; the future admin screens explain it.
- [Existing stacks keep the old rule until updated] → The proposal gives the update steps; the CHANGELOG entry repeats them.

## Verification

- Template tests: the `IceDepotAdmin` trust statement has the MFA condition; the `IceDepotUser` statements do not; the everyday user's policy is unchanged.
- moto deploy test still passes; `cfn-lint` clean.
- Manual, on a real account:
  1. `aws login` without MFA: `aws sts assume-role` into `IceDepotAdmin` is refused, into `IceDepotUser` works.
  2. The same refusal through IceDepot itself (a small script calling `core.auth` with the admin role ARN), to record the exact error for the future "turn on MFA, then run `aws login` again" message.
  3. Add MFA, `aws login` again: both roles work.
  4. 20 minutes or more after that `aws login` (past the 15-minute credential refresh), assume `IceDepotAdmin` again: it still works, so the MFA context survives the refresh.
  5. Update an existing stack in place; afterwards sign in to the console with the current password.
