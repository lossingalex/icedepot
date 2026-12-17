# Design

## Context

`core/scanner.py` returns a `ScanResult` and a `HashResult` (NFC relative paths, SHA-256, size and modified time read at hashing time). Nothing records what is archived yet. The app data folder comes from `core/config.data_dir()`, which tests point at a temporary folder through `ICEDEPOT_DATA_DIR`. Requirements are in the `catalog`, `archive-plan` and `command-line` deltas.

## Goals / Non-Goals

**Goals:**
- A catalog module the upload and verify pieces can write to without changing its schema again.
- A pure planning function: same inputs, same plan; no I/O besides catalog reads.

**Non-Goals:**
- No S3 call, no writes to the catalog from the CLI, no cost figures (see proposal).

## Decisions

**Standard library `sqlite3`, no ORM.** SQLite is in the plan (section 6), FTS5 will be needed later, and an ORM would be a new dependency for a handful of queries. Foreign keys are switched on for each connection. The default rollback journal is kept, not WAL, so the catalog stays one file, which suits the later snapshots (gzip of one file).

**Schema versions with `PRAGMA user_version` and a list of migration scripts.** Migration `n` takes the file from version `n-1` to `n`. Opening for writing runs the missing ones inside one transaction (`BEGIN IMMEDIATE`, so a second process waits instead of migrating twice). Version 1 creates `objects`, `aliases` and `batches` and an index on `objects(sha256)` and on `objects(collection, rel_path)` and `aliases(collection, rel_path)`. A higher version than the code knows raises `CatalogError` before any write. Alternative: create all tables of section 8 now. Rejected: columns of later tables (jobs, restores) are not designed yet and would need changes anyway.

**Read-only opening.** A missing file gives an in-memory catalog with the current schema. An existing file is opened with the SQLite URI `mode=ro`, so SQLite itself refuses writes. If its version is older than current, it is copied into memory with the backup API and the copy is upgraded. A read-only open never creates the app data folder.

**Column choices.** `objects.mtime_ns` (integer nanoseconds, as the scanner reads them) rather than a float; `status` limited by a CHECK to `uploading`, `verified`, `missing`; `key` UNIQUE; `rel_path` is where the file was found, so a renamed upload (`a (2).jpg`) still records `a.jpg`. `aliases` has UNIQUE(`object_id`, `collection`, `rel_path`): a path may hold different content over time, so a path alone is not unique. `batches.id` is text (the batch ID also names the manifest file later). Times are stored as UTC ISO 8601 text.

**Plan as data (`core/plan.py`).** `build_plan(hashes, collection, catalog) -> ArchivePlan`, where each entry has an action: `UPLOAD`, `ALREADY_ARCHIVED`, `DUPLICATE_OF_ARCHIVE`, `DUPLICATE_IN_BATCH`, `KEY_TOO_LONG`, plus the key (or the existing object's key) and whether it was renamed. The upload piece consumes the same entries. Per file, in scan order:
1. Key too long (natural key over 1,024 bytes): `KEY_TOO_LONG`.
2. A verified object at this path (own path or alias) has the same SHA-256: `ALREADY_ARCHIVED`.
3. Non-empty and the SHA-256 matches a verified object: `DUPLICATE_OF_ARCHIVE` with that object's key (the oldest, by ID, when several).
4. Non-empty and the content was planned for upload earlier in the batch: `DUPLICATE_IN_BATCH` with that file's key.
5. Otherwise `UPLOAD`: at the natural key if the catalog does not hold it, or holds it with the same SHA-256 but not verified (an unfinished upload); else at the first free `name (n).ext`, n from 2. "Free" means not in the catalog, not the natural key of any file of this batch, and not already given out in this plan. A suffixed key over 1,024 bytes becomes `KEY_TOO_LONG`.

An unfinished upload at the same key with the same content is planned again at that key; the upload piece resumes or confirms it with a conditional write.

**Extension rule.** The suffix goes before the last `.` of the file name, unless the name starts with its only dot (`.bashrc` → `.bashrc (2)`), as `PurePosixPath.suffix` does. `archive.tar.gz` → `archive.tar (2).gz`: simple and still unique.

**Collection validation** lives in `core/plan.py` (`collection_name(folder, given)`), so the CLI and the future web page share it. Root folders (`/`, `C:\`) have no name and need `--collection`.

**CLI.** `icedepot archive` reuses `_print_scan` and `_print_hashes`, then prints the plan. It opens the catalog read-only, validates the collection and the catalog before hashing, so a bad name or catalog fails before any file is read. The "not built yet" exit without `--dry-run` happens before scanning.

## Risks / Trade-offs

- [The catalog may lag the bucket when another computer archived without a synced catalog] → The plan is advisory; the upload piece writes with `If-None-Match: *`, and catalog sync comes with the snapshot piece (8.1).
- [Building the key set for suffixes loads all catalog keys of the collection] → Only keys with the same parent folder and stem prefix are queried (`key LIKE` with escaping), so large catalogs stay cheap.
- [A dry run hashes every file, which downloads cloud-only files] → Same free-space check as `scan --hash`, and the scan summary shows the download size first.

## Migration Plan

New file, version 1. Nothing to migrate. Removing the change leaves at most a `catalog.sqlite` created by tests in temporary folders.
