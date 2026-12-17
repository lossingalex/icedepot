# Tasks

## 1. Catalog version 2

- [x] 1.1 Add migration 2 (`batches.bucket`, `aliases.mtime_ns`), `bucket` on `start_batch` and `Batch`, `mtime_ns` on `add_alias`, and `records_at_path` (verified records with recorded time and bucket); verify with tests in `tests/unit/core/test_catalog.py` (upgrade from a version 1 file keeps rows with empty values, alias time returned instead of the object's, read-only open of a version 1 file)

## 2. Archive records

- [x] 2.1 Pass the bucket to `start_batch` and the hashed modified time to `add_alias` in `core/archive.py`, and add `mtime_ns` to alias manifest lines; verify with tests in `tests/unit/core/test_archive.py`

## 3. Safe-to-delete report (`core/report.py`)

- [x] 3.1 Implement the per-file decision (catalog-only and with this run's hashes) and the folder roll-up with the clutter-name exception; verify with tests for every scenario of `specs/safe-to-delete` (untouched, edited, never archived, unverified, alias, old alias, touched but same content, edited during the run, added during the run, nested folders, link, `*.tmp`, unreadable folder)
- [x] 3.2 Implement the note text and exclusive-create writing; verify with tests (content, path taken leaves the file unchanged, missing parent folder) and that the folder's files are unchanged after a report

## 4. Command line

- [x] 4.1 Print the report at the end of `icedepot archive` (also when there is nothing to upload), add `--note` (refused with `--dry-run`); verify in `tests/unit/test_cli_archive_upload.py`
- [x] 4.2 Add `icedepot report FOLDER` with `--collection`, `--ignore`, `--note`; verify in a new `tests/unit/test_cli_report.py` (after an archive, no catalog, no file read and no AWS call, note path taken)
- [x] 4.3 Describe the report, `--note` and `icedepot report` in `README.md`
- [x] 4.4 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## 5. Review round 1

- [x] 5.1 Read each file's details again before listing it as safe; verify with a test where the listing's time differs and one where the file is gone
- [x] 5.2 Refuse a note path inside the described folder, and a taken path, before reading any file; verify with core and CLI tests (case-insensitive on macOS and Windows, `..`)
- [x] 5.3 Record modified times confirmed by an archive run (`objects.seen_mtime_ns`, alias `mtime_ns`); verify that `report` finds a touched file and a version 1 alias safe after a run
- [x] 5.4 Key prefixes from the listed keys, file-only count of files left out, and a report failure after the uploads keeps the summary; verify with tests

## 6. Review round 2

- [x] 6.1 Skip the case-sensitive note path test on Windows, and compare existing parent folders with `os.path.samefile`; verify with a simulated case-insensitive drive test and a green Windows CI run

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
