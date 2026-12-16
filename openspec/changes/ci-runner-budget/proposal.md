# Proposal

## Why

The repository is private on the free GitHub plan, so Actions minutes are limited and macOS minutes count 10 times. Two problems waste them today:

- CI starts on every push to every branch and on every pull request, so each push to a pull request branch runs the whole workflow twice.
- The last two runs on `main` failed (run 57 on `d1ef7c9`, run 48 on `a09da5a`). The tests did not fail: the macOS jobs never got a runner. Each one sat in the queue for 15 minutes and GitHub cancelled it with "The job was not acquired by Runner of type hosted even after multiple attempts", next to the notice "Due to capacity constraints, jobs targeting macOS arm64 runners may experience longer queue times". In run 48 one macOS job did get a runner after 10 minutes and passed in 17 seconds. Linux and Windows passed in both runs. Asking for three macOS runners at once, for Python 3.11, 3.12 and 3.13, makes it likely that at least one is never picked up.

## What Changes

- CI runs on pull requests, on pushes to `main` and on manual runs only. Pushes to other branches no longer start it, so a pull request is checked once per push.
- On pushes to `main`, macOS runs one job (Python 3.13) instead of three. Windows keeps Python 3.11 to 3.13. Manual runs keep the full matrix, three macOS jobs included.
- The audit, license, OpenSpec and secret-scan jobs follow the same triggers.
- Update `docs/SPEC.md` section 13 (CI matrix line) to match, since the cost plan itself changes.

The platform coverage on `main` stays the same: Linux, macOS and Windows. Python 3.11 and 3.12 on macOS are still covered on Linux and Windows, and by any manual run.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-checks`: CI triggers (pull requests, pushes to `main`, manual runs) and the macOS matrix on pushes to `main`.

## Impact

- `.github/workflows/ci.yml`: the `on:` triggers and the `check-full` matrix.
- `docs/SPEC.md` section 13.
- No code, dependency or safety-rule change.
