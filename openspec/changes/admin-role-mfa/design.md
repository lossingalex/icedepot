# Design

## Context

See proposal.md. Both roles trust the everyday user's ARN and the account root ARN (`arn:aws:iam::<account>:root`, which means any identity in the account that has `sts:AssumeRole` rights). The app assumes roles directly from the signed-in session (`core/auth.py`), never role to role.

## Decisions

- **Condition on the trust policy:** `Bool: {aws:MultiFactorAuthPresent: "true"}` on the `IceDepotAdmin` statement. The trust policy is the one place that covers every caller, the everyday user and other identities in the account. `Bool` and not `BoolIfExists`: a missing key (long-term access keys) must be refused too.
- **Same condition in the everyday user's policy:** split `UseTheIceDepotRoles` into `UseTheUserRole` (no condition) and `UseTheAdminRoleWithMfa` (with the condition). The two locks are independent, so a later edit to one does not open admin without MFA.
- **`IceDepotUser` without MFA:** everyday work stays possible right after the first sign-in, before MFA is set up, and the role cannot delete originals.
- **No `aws:MultiFactorAuthAge` limit:** `aws login` sessions refresh for up to 12 hours; a short age limit would refuse admin mid-session in a way the person cannot see. The app's own confirmation step guards each delete. Can be added later.

## Risks / Trade-offs

- [`aws login` credentials might not carry MFA context on some setups] → Found working in a published test; the manual real-account test checks it on our stack before merge of the apply.
- [A person without MFA cannot reach admin] → Intended. The setup page says so; the future admin screens explain it.
- [Existing stacks keep the old rule until updated] → The proposal gives the update steps; the CHANGELOG entry repeats them.

## Verification

- Template tests: the `IceDepotAdmin` trust statement has the MFA condition; the everyday user's admin statement has it; the `IceDepotUser` statements do not.
- moto deploy test still passes; `cfn-lint` clean.
- Manual, on a real account: `aws login` without MFA, `aws sts assume-role` into `IceDepotAdmin` is refused and into `IceDepotUser` works; after adding MFA and `aws login` again, both work.
