# Tasks

## 1. Core

- [x] 1.1 Add `core/awake.py`: `keep_awake()` with macOS `caffeinate`, Windows `SetThreadExecutionState`, not available elsewhere, never raising, always ending; verify in `tests/unit/core/test_awake.py` with fakes, plus the real tool on macOS and Windows only

## 2. Command line

- [x] 2.1 Keep the computer awake in `archive` (hashing, then uploads, not during the question), `archive --dry-run`, `scan --hash` and `rebuild-catalog`, and print the keep-awake line; verify in the CLI tests
- [x] 2.2 Make every test act like a system without keep-awake (`tests/conftest.py`)
- [x] 2.3 Describe keep-awake in `README.md`
- [x] 2.4 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
