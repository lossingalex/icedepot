# Design

## Context

See proposal.md, Why. Today `ci.yml` has a `check` job (Linux, Python 3.11 and 3.13) for every event and a `check-full` job (macOS and Windows, Python 3.11 to 3.13, plus Linux 3.12) for pushes to `main` and manual runs. One workflow run covers both, so a macOS job with no runner turns the whole run red.

## Goals / Non-Goals

**Goals:** one CI run per push to a pull request; fewer macOS runners requested; a `main` CI result that reflects real checks; macOS re-runnable on its own; manual and push runs that do not cancel each other.

**Non-Goals:** changing what the checks do; running macOS on pull requests (that waits until the repository is public); self-hosted runners.

## Decisions

- **Triggers of `ci.yml`:** `push` with `branches: [main]`, `pull_request` and `workflow_dispatch`. Alternative: keep `push` for all branches and skip when a pull request exists; GitHub has no simple way to know that inside the workflow, and branches without a pull request do not need CI. Tag pushes no longer start CI. The S10 release workflow, which runs on tags, must run its own checks before publishing; S10 owns that.
- **Separate `macos.yml`** with `push: branches: [main]` and `workflow_dispatch`. Alternatives: (a) keep macOS in `ci.yml` with `continue-on-error`: a job that never gets a runner is cancelled by GitHub, and the whole run still ends as failed (run 57), so it would not keep `main` green; it would also hide real macOS failures. (b) A scheduled macOS run: it would not tie a result to each merge. A separate workflow keeps real Linux and Windows results green and lets the maintainer press "Re-run all jobs" for macOS only.
- **macOS job list:** in `macos.yml` the matrix has `os: [macos-latest]` and `python: ${{ github.event_name == 'workflow_dispatch' && fromJSON('["3.11", "3.12", "3.13"]') || fromJSON('["3.13"]') }}`. Since the workflow has only these two triggers, push gets 3.13 only and a manual run gets all three. Simpler than an `exclude` expression in a shared matrix. Python 3.13 on push: macOS-specific bugs come from the platform (file names, permissions, Photos), not the Python minor version, and 3.11 and 3.12 are tested on Linux and Windows.
- **Linux and Windows in `ci.yml`:** `check` stays Linux 3.11 and 3.13 for every event; `check-full` becomes Windows 3.11 to 3.13 plus Linux 3.12, on pushes to `main` and manual runs.
- **Concurrency:** group `ci-${{ github.workflow }}-${{ github.event_name }}-${{ github.ref }}` in both workflows, so manual and push runs are in different groups. Pull request runs still cancel older runs of the same pull request.
- **Unacquired macOS job:** the job shows as cancelled with no steps run, and the macOS run may show as failed. The main CI workflow is not affected. Re-run the macOS workflow alone. The M0 exit criterion for macOS is met when the latest commit on `main` has a passing macOS run, re-runs allowed.

## Risks / Trade-offs

- [The macOS run on `main` may stay without a runner after several re-runs while the shortage lasts] → Linux and Windows still gate the merge; re-run later; the M0 exit waits for one passing macOS run.
- [A bug that only shows on macOS with Python 3.11 or 3.12 is missed on merge] → Start the macOS workflow by hand before a release.
- [Tag pushes no longer run CI] → Noted for S10.

## Verification

Before archiving: the pull request gets one run of `ci.yml` with Linux jobs only; after merge, the push to `main` starts `ci.yml` (Linux and Windows) and `macos.yml` with one job; a manual run of `macos.yml` lists three jobs; a manual run does not cancel a push run.
