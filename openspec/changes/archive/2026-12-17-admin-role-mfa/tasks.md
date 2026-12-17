# Tasks

## 1. Template

- [x] 1.1 Add `aws:MultiFactorAuthPresent` `true` (`Bool`) to the `IceDepotAdmin` trust policy
- [x] 1.2 Template tests: the admin trust policy has the condition, `IceDepotUser` has none; `cfn-lint` clean

## 2. Setup steps and docs

- [x] 2.1 Setup page: MFA is needed for admin features; run `aws login` again after turning it on
- [x] 2.2 README setup: add an MFA step between creating the stack and `aws login`
- [x] 2.3 `docs/SPEC.md` section 9 (`IceDepotAdmin` row) and section 10.1 (`aws sso login` gets `IceDepotUser` only; admin for Identity Center in v0.4)
- [x] 2.4 CHANGELOG: the change and how to update an existing stack
- [x] 2.5 `docs/aws-access.md`: plain-language page on the IceDepot user, the two roles, MFA, root and the console, linked from the README

## 3. Verify

- [x] 3.1 `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Manual real-account test by the maintainer (2026-12-17, fresh stack from this branch): without MFA the console switch to `IceDepotAdmin` was refused; after assigning MFA and signing in again, the switch worked. Not done before merge: the 20-minute check after `aws login`, the app-side check after `aws login`, and the in-place update (not applicable to a fresh stack).
- Archived on this branch before merge.
