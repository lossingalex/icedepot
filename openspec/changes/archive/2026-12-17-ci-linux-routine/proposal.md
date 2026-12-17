# Proposal

## Why

The repository is private on the free GitHub plan, so Actions minutes are limited: Windows minutes count twice and macOS minutes ten times. Today every push to `main` runs Linux, Windows (three jobs) and macOS, so each merge spends many times the minutes of a pull request run. Once the monthly minutes are used up, no job starts at all and pull requests can no longer be checked.

## What Changes

- Routine runs use Linux only. Pull requests and pushes to `main` run Linux with Python 3.11 and 3.13, plus the audit, license, OpenSpec and secret-scan jobs. Pushes to `main` no longer run Linux 3.12, Windows or macOS.
- The full matrix (Linux 3.12, Windows 3.11 to 3.13, macOS 3.11 to 3.13) runs only when the maintainer starts the workflows by hand, or when a GitHub release is published.
- A newer push to the same pull request, or a newer push to `main`, cancels the run still going for the older commit. Manual and release runs are never cancelled, and manual and push runs still do not cancel each other.
- Update `docs/SPEC.md` section 13 (the CI matrix line) and the "Done means" line, so macOS and Windows are checked with a manual run before a milestone ends.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-checks`: CI triggers and matrix, the macOS workflow, and which runs cancel each other.

## Impact

- `.github/workflows/ci.yml` and `.github/workflows/macos.yml`: triggers, conditions, concurrency, header comments.
- `docs/SPEC.md` section 13 and the "Done means" line.
- No code, dependency or safety-rule change.
