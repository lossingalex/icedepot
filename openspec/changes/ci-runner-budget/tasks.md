# Tasks

## 1. Workflow

- [ ] 1.1 Limit `push` to `main` in `.github/workflows/ci.yml`; keep `pull_request` and `workflow_dispatch`
- [ ] 1.2 Make the `check-full` macOS matrix Python 3.13 only on pushes to `main`, and Python 3.11 to 3.13 on manual runs
- [ ] 1.3 Update the cost-plan comment at the top of `ci.yml`

## 2. Plan

- [ ] 2.1 Update the CI matrix line in `docs/SPEC.md` section 13

## 3. Verify

- [ ] 3.1 `uv run poe check` and `openspec validate --all --strict` pass
- [ ] 3.2 The pull request gets one CI run per push, with Linux jobs only

## Workflow follow-up

- After merge, confirm the push run on `main` has one macOS job and passes; start a manual run to confirm the full matrix
- Archive this change on the same branch before merge
