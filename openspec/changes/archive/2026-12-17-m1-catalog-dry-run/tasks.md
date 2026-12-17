# Tasks

## 1. Catalog

- [x] 1.1 `core/catalog.py`: open for writing (create folder and file, migrations in one transaction, refuse newer versions and non-SQLite files); verify with tests for first use, newer version, not a catalog
- [x] 1.2 Read-only open (missing file gives an empty in-memory catalog, `mode=ro`, older schema upgraded in memory only); verify with tests that no file or folder is created and writes fail
- [x] 1.3 Records: add object, add alias, start batch; lookups by key, by SHA-256 (verified only), by path (own path and aliases), keys with a prefix; verify with tests for each `catalog` scenario

## 2. Archive plan

- [x] 2.1 `core/plan.py`: collection name default and validation; verify with tests for default name, slash, `.`/`..`, control characters, spaces, root folder
- [x] 2.2 `build_plan`: keys, already archived, duplicates of archive and in batch, empty files, renamed keys, key length, totals; verify with tests for every `archive-plan` scenario, and that the catalog file and folder files are unchanged

## 3. Command

- [x] 3.1 `icedepot archive FOLDER --dry-run [--collection] [--ignore]`, and the stop without `--dry-run`; verify with CLI tests: first dry run creates no catalog, renamed and duplicate output, invalid collection, not enough space, no dry run reads no file
- [x] 3.2 README (the new command) and CHANGELOG; verify the README command runs as written against a temporary folder

## 3b. Review round 1

- [x] 3b.1 Catalog errors by SQLite result code: "move it away" only for a non-database or another program's database; own messages for a locked catalog and a leftover journal; write open recovers the journal; tests for each
- [x] 3b.2 An interrupted or missing upload at the same path and content keeps its (renamed) key; spec scenario and tests
- [x] 3b.3 Nits: GLOB prefix query on the key index, `os.path.abspath` for the default collection, Cf/Zl/Zp and all whitespace refused, 255-byte collection limit, `PRAGMA application_id`, rollback only inside a transaction, test that the dry run creates no AWS client or session

## 4. Verify

- [x] 4.1 `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Review, then archive this change on the same branch before merge.
- Optional later: label an UPLOAD that resumes an unfinished upload (reviewer suggestion, deferred to the upload piece).
