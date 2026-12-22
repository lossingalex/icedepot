## Context

See proposal.md for why.

## Goals / Non-Goals

**Goals:**
- Shorter checks, here and in CI, with the same tests, systems, Python versions and coverage.

**Non-Goals:**
- Fewer systems or Python versions, or tests left out for some changes.

## Decisions

1. **Side by side in `poe check`, not in the pytest settings.** `uv run pytest` stays in one process, which is easier to debug and to read. Each process has its own temporary folders and its own simulated AWS, as each test already does. pytest-xdist refuses to run when the processes list different tests. That happened once: two test names were made from gzip data, which holds the time. They now have fixed names.
2. **One loader for all sessions.** boto3 clients of one session already share a loader. The tests now share it between sessions too. It only hands out boto3's own files, so nothing about credentials, regions or requests is shared.
3. **Windows disk.** Measured on GitHub with four variants: temporary files on the runner's own disk took the tests from 439 to 197 seconds. Turning the virus scanner off changed little (it is off already) and more processes changed nothing. Only the tests that add hundreds of rows turn SQLite's waiting off; every other test keeps the app's own setting.
4. **Same files, same result.** On a push to `main`, a small job compares the files (the git tree) of the merge commit with those of the pull request's last commit, and looks for a passed run of the same workflow. If GitHub cannot be asked, or anything differs, the tests run. The dependency audit, license check, OpenSpec validation and secret scan always run: they take seconds, and new advisories and the squashed commit are new even when the files are not. The job may only read.
5. **Format, lint and types stay in every job.** Together they take about 4 seconds, and the type check looks at different code on each system.

## Risks / Trade-offs

- [A test that measures time can be slower next to others] → the only one allows a second for a search that takes well under half of that here.
- [A pull request merged before its macOS checks end] → its macOS run has not passed, so the macOS tests run again on `main`.
