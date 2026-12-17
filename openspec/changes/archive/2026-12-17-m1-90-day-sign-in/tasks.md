# Tasks

## 1. Setup stack

- [x] 1.1 Add the `aws:MultiFactorAuthAge` limit (12 hours) to the `IceDepotAdmin` trust policy; verify in `tests/unit/setup_stack/test_template.py` (both conditions, `IceDepotUser` still without MFA, cfn-lint clean)

## 2. Setup steps

- [x] 2.1 Add the sign-in duration step after the stack is created and before signing out of root, and the 12-hour rule in the MFA step, in `setup_guide.py`; verify on the setup page and in `icedepot setup aws` output

## 3. Docs

- [x] 3.1 Describe the step, the 90-day session, the 12-hour admin rule and the risk in `README.md` and `docs/aws-access.md`; record the console step and the 12 hours in `docs/SPEC.md` (10.1)
- [x] 3.2 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
