# Tasks

## 1. Workflows

- [ ] 1.1 Limit `push` to `main` in `.github/workflows/ci.yml`; keep `pull_request` and `workflow_dispatch`
- [ ] 1.2 Remove macOS from `ci.yml`; `check-full` keeps Windows 3.11 to 3.13 and Linux 3.12
- [ ] 1.3 Add `.github/workflows/macos.yml`: push to `main` and manual runs; Python 3.13 on push, 3.11 to 3.13 on manual runs; same steps and pinned actions as `ci.yml`; read-only permissions
- [ ] 1.4 Add `github.event_name` to the concurrency group in both workflows
- [ ] 1.5 Update the cost-plan comment at the top of `ci.yml`

## 2. Plan

- [ ] 2.1 Update the CI matrix line in `docs/SPEC.md` section 13
- [ ] 2.2 Update the M0 exit criterion in `docs/SPEC.md` section 14: macOS is met by a passing macOS run on the latest `main` commit, re-runs allowed

## 3. Verify

- [ ] 3.1 `uv run poe check` and `openspec validate --all --strict` pass
- [ ] 3.2 The pull request gets one run of `ci.yml` per push, with Linux jobs only, and no `macos.yml` run

## Workflow follow-up

- After merge: the push to `main` starts `ci.yml` (Linux and Windows) and `macos.yml` with one job; a manual run of `macos.yml` lists three jobs; re-run `macos.yml` if it gets no runner
- Archive this change on the same branch before merge
