# Design

## Context

See proposal.md for why. What exists: `scanner.scan` lists a folder with size and modified time (nanoseconds) and sorts entries into files, ignored, skipped and unreadable; `catalog.objects_at_path` finds every object recorded at a path, as its own path or as an alias; `archive.carry_out` uploads, verifies and records objects and aliases, and the CLI prints a summary. The catalog is at schema version 1 and stores no bucket, and aliases store no modified time.

## Goals / Non-Goals

**Goals:**
- One core function decides what is safe, used by both `archive` (with this run's hashes) and `report` (catalog only).
- Err on the side of "not safe": any doubt keeps a file or folder off the list.

**Non-Goals:**
- Re-hashing in `report` (that is what running `archive` again does, and it costs a full read of every file).
- Asking S3 again in `report` (integrity audit, later).

## Decisions

**1. Evidence comes from catalog records, never from the plan alone.** For each scanned file, `core/report.py` reads the verified records at its path through a new `Catalog.records_at_path(collection, rel_path)`, which returns, for each object recorded there, its key, SHA-256, size, the modified time recorded *for that path* (the object's own `mtime_ns`, or the alias's `mtime_ns`, which may be empty) and the bucket of the object's batch. Only `verified` objects count. This way even the in-run report only says "safe" for what the catalog now holds as verified, so a failure that the plan did not foresee cannot slip through.

**2. Two ways to match a file to a record.** Without hashes (`report`): a record matches when its size equals the file's current size and its recorded time equals the file's current modified time; a record with no recorded time never matches and gives the "archived, not confirmed" reason. With this run's hashes (`archive`): a record matches when its SHA-256 and size equal the file's hash, and the file's current size and modified time equal those read when it was hashed. This lets a file whose modified time changed without its content changing be confirmed by re-running `archive`, without IceDepot rewriting the time recorded at upload. Alternative rejected: updating the recorded times on every run, because the recorded time is part of what was uploaded (object metadata, manifest) and must stay the same.

**2b. Fresh stat before "safe".** The scan's stat values come from `os.scandir`, which on Windows reads them from the folder listing; for a file open for writing those can lag. Before a file is listed as safe, `os.stat(path, follow_symlinks=False)` is read again and must show a regular file with the expected size and modified time.

**2c. Confirmations stick.** When an archive run confirms a file by hash at a path whose current modified time the catalog does not hold, the run records it: an alias's `mtime_ns` is replaced (it is only an observation), and for an object's own path a new `objects.seen_mtime_ns` is set, so the upload time (also in the object metadata and manifest) never changes. A catalog-only match accepts either time. This makes "run `icedepot archive` again to confirm" true for touched files and version 1 aliases. These confirmations are local observations and are not written to a manifest: a rebuilt catalog may lack them, and the next archive run records them again.

**3. Re-scan after the uploads.** The archive report is built from a fresh `scanner.scan` of the folder taken after `carry_out` (names and stat values only, cheap). The run's hashes are passed as a `rel_path → HashedFile` map. Files that appeared during the run are not in the map and are matched from the catalog like in `report`, which usually means "not archived".

**4. Folders.** Every scanned entry (file, ignored, skipped, unreadable) belongs to all its parent folders, up to the chosen folder (`""`). A folder is blocked by any file that is not safe, any skipped or unreadable entry, and any ignored entry whose name is not one of the clutter names (`.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini`, matched like the scanner does: case-insensitive, NFC). An unreadable folder blocks itself and its parents. Empty folders are not listed by the scanner, so they do not block. The report lists only topmost safe folders (a safe folder whose parent is safe is left out), then safe files whose folder is not safe.

**5. Catalog version 2** is a second migration: `ALTER TABLE batches ADD COLUMN bucket TEXT` and `ALTER TABLE aliases ADD COLUMN mtime_ns INTEGER`. Both are nullable so old rows stay valid. `start_batch` takes the bucket, `add_alias` takes the modified time. `open_read_only` already upgrades an older file in memory only.

**6. The note** is written with `open(path, "x", encoding="utf-8", newline="\n")`: exclusive create, so an existing file is never replaced and a race with another program cannot clobber one. A failure (exists, folder missing, no permission) is reported and leaves no partial file behind only when the open fails; if writing fails after the open, the partial note is left as is (IceDepot never deletes local files) and the message says so. Times in the note use the computer's local time with its UTC offset. The bucket comes from the batches of the safe files; if they name several buckets, all are listed; if none is known (version 1 rows), the note says the bucket is the IceDepot bucket of the account. Restore steps without IceDepot: S3 console, select the object, Actions, Initiate restore, Bulk retrieval, wait up to 48 hours, then Download; with IceDepot: the restore feature planned for v0.3.

**6b. Note path checks.** `check_note_path` runs before any file is read and again just before writing: the path must not exist (a file, folder or link, dangling or not) and must not resolve inside the described folder (a note there would be deleted with the files). Paths are resolved, NFC-normalised, and case-folded on macOS and Windows, whose file systems usually ignore case; each existing folder above the note is also compared with the described folder by `os.path.samefile`, which catches case-insensitive drives (FAT, exFAT, NTFS) used from Linux. The note's key prefixes come from the listed keys, since a copy may be an alias of an object in another collection; its count of files left out counts files only, not links or unreadable entries.

**7. Exit codes.** `report` exits 0 once printed (the content of the report is not an error). `archive` keeps its codes; a note that cannot be written, or a report that cannot be made after the uploads (folder gone), makes it exit 1 unless it already exits non-zero, and the summary and the "local files were not changed" line are still printed.

## Risks / Trade-offs

- [A file edited with its modified time restored to the old value would look unchanged] → Same rule as SPEC 5.1 step 9; size is also checked; running `archive` again re-checks by hash. Documented in the report's help text.
- [Large folders make a long list] → Only topmost safe folders are listed; safe files inside them are counted, not listed. The note lists every safe file, as it is a record to keep.
- [A file on a cloud drive that is cloud-only] → Its stat values still come from the placeholder; reading it is not needed for the report, so nothing is downloaded.

## Migration Plan

The catalog upgrades itself to version 2 the first time it is opened for writing. Rolling back to an older IceDepot is refused with "made by a newer IceDepot", as for any newer catalog.
