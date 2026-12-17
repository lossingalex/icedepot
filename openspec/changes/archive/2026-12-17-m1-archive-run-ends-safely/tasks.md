# Tasks

## 1. File dates

- [x] 1.1 `media.file_date` counts from 1970 in UTC and never raises (offset of today, then UTC, as fallbacks); verify in `tests/unit/core/test_media.py` with dates at and before 1970, a failing local zone and out-of-range times
- [x] 1.2 An error while preparing a file's media becomes its thumbnail problem; verify in `tests/unit/core/test_archive_recovery.py`

## 2. Runs that end early

- [x] 2.1 `archive.carry_out` writes the manifest and finishes the batch on an unexpected error, then raises it again; verify in `tests/unit/core/test_archive_recovery.py`
- [x] 2.2 `archive.finish_unfinished` writes the missing manifest from the catalog (or keeps the one in the bucket) and finishes the batch; it runs at the start of every `carry_out` and in the command line's "nothing to upload" path; verify in `tests/unit/core/test_archive_recovery.py` and `tests/unit/test_cli_archive_upload.py`
- [x] 2.3 The archive page lists what was finished with its warnings

## 3. Stopping the server

- [x] 3.1 `ArchiveRunner.wait`; verify in `tests/unit/web/test_archive_page.py`
- [x] 3.2 `icedepot serve` stops a page run and waits for it after Ctrl+C, a second Ctrl+C quits at once; verify in `tests/unit/test_cli.py`
- [x] 3.3 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
