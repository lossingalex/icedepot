# Tasks

## 1. Core

- [x] 1.1 Add the `stop` check to `archive.carry_out` with a test that stops after the first of 3 files
- [x] 1.2 Add `core/archive_job.py` (`ArchiveJob.prepare`, `ArchiveJob.upload`, `view`, `stop`, `local_region`, `catalog_info`) with tests covering each `archive-page` requirement it backs (moto, temporary folders)
- [x] 1.3 Use `archive_job.local_region` and `archive_job.catalog_info` from `cli/main.py`; existing CLI tests still pass

## 2. Web

- [x] 2.1 CSRF token helper and form check, with tests (accepted with the token, 403 without)
- [x] 2.2 `web/archive.py`: runner (one run at a time), routes, folder browser, macOS picker, note download
- [x] 2.3 Templates `archive.html`, `archive_run.html`, `browse.html` and CSS; no script, refresh while running
- [x] 2.4 Home page: new status line and archive link; update its test
- [x] 2.5 Web tests for every `archive-page` scenario

## 3. Checks

- [x] 3.1 `openspec validate --all --strict` and `uv run poe check` pass
