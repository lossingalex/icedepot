# Proposal

## Why

The repository is public, so GitHub Actions minutes are free. While it was private, CI ran only Linux (Python 3.11 and 3.13) on pull requests, and Windows and macOS only after a merge to `main`, to save minutes (`docs/SPEC.md`, section 13). As a result, two Windows test failures reached `main` unseen. `docs/going-public.md` step 8 says to run the full matrix on every pull request once public. This change does that.

## What Changes

- **Main CI workflow (`ci.yml`).** Every pull request, push to `main` and manual run checks Linux and Windows with Python 3.11, 3.12 and 3.13. The separate "push to main only" job is removed.
- **macOS workflow (`macos.yml`).** Also runs on pull requests, and always with Python 3.11, 3.12 and 3.13. It stays a separate workflow, so a macOS job that GitHub never gives a runner does not change the result of the main CI workflow. A newer run for the same pull request may cancel the older one, as in `ci.yml`.
- **Windows fixes found by the new matrix.**
  - `media.file_date` turns a time into local time from UTC, not from a naive local time, which fails on Windows for times close to 1970-01-01 ("Invalid argument"). The result is the same on every system.
  - The test of finding ffmpeg on the PATH keeps the real platform on Windows, where `shutil.which` reads `sys.platform` and would not look for `ffmpeg.exe` under a fake "linux".
- **Docs.** `docs/SPEC.md` section 13 and `docs/going-public.md` say what is now done.

## Not in this piece

- Changing GitHub settings, such as the required status checks of the branch ruleset. The maintainer sets those by hand.

## Capabilities

### Modified Capabilities
- `quality-checks`: which systems and Python versions CI runs on, and when.

## Impact

- `.github/workflows/ci.yml`, `.github/workflows/macos.yml`, `src/icedepot/core/media.py`, two tests, `docs/SPEC.md`, `docs/going-public.md`.
- No new dependency. Safety rules hold: no local file is touched differently, no AWS change, no network call.
