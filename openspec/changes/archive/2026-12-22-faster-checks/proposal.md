## Why

A pull request waits 11 to 16 minutes for its checks, most of it for the Windows tests. The time of 22 CI runs and a profile of the test run show where it goes:

- The tests run one at a time, on machines with four processor cores.
- More than a quarter of the test time goes to reading the same boto3 description files again for each new session (about 4,700 reads).
- On Windows, the temporary folder is on a slow disk, and five tests that add hundreds of files to a catalog wait for that disk after each row. One of them took 250 seconds there.
- Each merge runs all tests a second time on `main`, nearly always on the very files the pull request had just passed with.
- One in four macOS jobs never gets a machine (136 of 516 since December 17), and is dropped after 15 to 25 minutes.

No two tests have the same body, so there is no duplicate test to remove.

## What Changes

- `uv run poe check` runs the tests side by side, one process per processor core.
- On Windows, temporary files go to the runner's own disk, and those five tests add their rows without waiting for the disk.
- The large catalog of the search tests is built once, not once per process.
- All boto3 sessions of a test run share one reading of boto3's own description files.
- On a push to `main`, the test jobs are skipped when the merged pull request had the very same files and its run passed. In every other case they run.
- A macOS job that waits for a machine does not hold up a merge; its result is followed up afterwards.

The same tests run, on the same systems and Python versions, with the same coverage.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `quality-checks`: tests side by side; no second run on `main` for files already checked; macOS jobs without a machine do not hold up a merge.

## Impact

- `pyproject.toml`, `uv.lock`, `tests/conftest.py`, the tests above, `.github/workflows/`, a new `.github/already-checked.sh`, CLAUDE.md, CONTRIBUTING.md, `docs/SPEC.md`, `docs/going-public.md`.
- New development dependency: pytest-xdist (MIT), with execnet (MIT). It is the pytest team's own way to run tests in several processes. It is not part of the installed app.
