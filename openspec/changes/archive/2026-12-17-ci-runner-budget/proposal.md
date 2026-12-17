# Proposal

## Why

The repository is private on the free GitHub plan, so Actions minutes are limited and macOS minutes count 10 times. Two problems waste them today:

- CI starts on every push to every branch and on every pull request, so each push to a pull request branch runs the whole workflow twice.
- Every push run on `main` has failed: runs 9, 13, 24, 35, 48 and 57 failed, and run 64 was cancelled by hand. The tests did not fail. Linux and Windows passed every time. The macOS jobs never got a runner: only 5 of 22 macOS jobs were ever picked up, counting manual run 30 and its re-run. A job that gets no runner sits in the queue for 15 minutes, then GitHub cancels it with "The job was not acquired by Runner of type hosted even after multiple attempts", next to the notice "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times". The shortage is GitHub-wide since early November and also hits the `macos-15` and Intel labels. When a macOS job does get a runner it passes (run 48: 17 seconds after a 10-minute wait).
- Manual runs and push runs on the same branch share one concurrency group, so they cancel each other's waiting runs (run 61 was cancelled 2 seconds after manual run 63 was queued).

## What Changes

- The main CI workflow runs on pull requests, on pushes to `main` and on manual runs only. Pushes to other branches, and tag pushes, no longer start it, so a pull request is checked once per push. It keeps Linux (Python 3.11 to 3.13 on `main` and manual runs, 3.11 and 3.13 on pull requests) and Windows (3.11 to 3.13 on `main` and manual runs), plus the audit, license, OpenSpec and secret-scan jobs.
- macOS moves to its own workflow, `macos.yml`, on pushes to `main` and on manual runs. Pushes to `main` ask for one macOS job (Python 3.13) instead of three; manual runs ask for Python 3.11 to 3.13. The main CI result then shows only real check results, and macOS can be re-run on its own when GitHub has no runner.
- What an unacquired macOS job means: it is not a test failure. The job shows as cancelled with no steps run and the macOS run may show as failed; the main CI result is unaffected, the maintainer re-runs the macOS workflow alone, and it counts as passed once a re-run passes.
- Concurrency groups include the event name, so a manual run and a push run never cancel each other.
- Update `docs/SPEC.md`:
  - Section 13, the CI matrix line, to match.
  - Section 14, the M0 exit criterion "CI green on Linux, macOS and Windows", to say how macOS is met: the latest commit on `main` has a passing macOS job, re-runs allowed.

Python 3.11 and 3.12 on macOS stay covered by manual runs, and on every merge by Linux and Windows.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-checks`: CI triggers and the main CI matrix (modified); a separate macOS workflow, and manual and push runs that do not cancel each other (added).

## Impact

- `.github/workflows/ci.yml`: triggers, concurrency group, no macOS jobs.
- New `.github/workflows/macos.yml`.
- `docs/SPEC.md` sections 13 and 14.
- No code, dependency or safety-rule change.
