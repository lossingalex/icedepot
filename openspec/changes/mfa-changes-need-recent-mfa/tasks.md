# Tasks

## 1. Template

- [x] 1.1 Everyday user: allow the five MFA device changes only with `aws:MultiFactorAuthPresent` `true` and `aws:MultiFactorAuthAge` below 900; keep listing unconditional
- [x] 1.2 Two Deny statements for the same five actions: `BoolIfExists` `aws:MultiFactorAuthPresent` `false`, and `NumericGreaterThanEqualsIfExists` `aws:MultiFactorAuthAge` 900
- [x] 1.3 Template tests: the conditions, the Deny statements, listing without MFA, `IceDepotAdmin` unchanged, the age limit matches the setup steps; `cfn-lint` clean

## 2. Setup steps and docs

- [x] 2.1 Setup steps: the MFA step is done as root (IAM, Users, the IceDepot user, Security credentials, Assign MFA device), before signing out of root, and says the user can change its devices later only in a sign-in with MFA from the last 15 minutes
- [x] 2.2 README setup steps and `docs/aws-access.md` (MFA section, IceDepot user table, locked out)
- [x] 2.3 `docs/SPEC.md` section 9 (IAM user row, notes) and decisions table
- [x] 2.4 CHANGELOG: the change and how to update an existing stack

## 3. Verify

- [x] 3.1 `uv run poe check` and `openspec validate --all --strict` pass
