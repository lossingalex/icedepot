# Tasks

## 1. Template

- [ ] 1.1 Add `aws:MultiFactorAuthPresent` `true` (`Bool`) to the `IceDepotAdmin` trust policy
- [ ] 1.2 Split the everyday user's `sts:AssumeRole` statement: `IceDepotUser` without condition, `IceDepotAdmin` with the MFA condition
- [ ] 1.3 Template tests for both conditions, and that `IceDepotUser` has none; `cfn-lint` clean

## 2. Setup steps and docs

- [ ] 2.1 Setup page and README: MFA is needed for admin features; run `aws login` again after turning it on
- [ ] 2.2 `docs/SPEC.md` section 9, the `IceDepotAdmin` row
- [ ] 2.3 CHANGELOG: the change and how to update an existing stack

## 3. Verify

- [ ] 3.1 `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Manual real-account test (maintainer): admin refused without MFA, allowed after MFA and a new `aws login`; existing stack updated in place
- Archive this change on the same branch before merge
