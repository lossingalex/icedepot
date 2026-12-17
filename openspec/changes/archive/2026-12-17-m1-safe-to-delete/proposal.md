# Proposal

## Why

IceDepot can now archive and verify a folder (`archive-upload`), but it does not yet tell the user which local copies they can delete. That answer is the point of the archive flow (`docs/SPEC.md` 2 goal 1, story S1, 4.1, 5.1 step 9, 22) and the M1 exit criterion needs "local space freed". The app never deletes anything itself (safety rule 2), so it must give a clear, conservative list and a note the user can keep.

## What Changes

- New "safe to delete" report for a folder:
  - A file is safe to delete only when the catalog holds a verified object for its path (as the object's own path or as an alias) and the file's size and modified time are the same as when it was hashed. Anything else is not safe, with the reason: not archived, or changed since it was archived.
  - A folder is safe to delete only when every file in it, at any depth, is safe, and nothing in it was skipped (links, Google pointer files, library bundles, iCloud placeholders), could not be read, or was ignored by a pattern other than the system clutter files `.DS_Store`, `._*`, `Thumbs.db` and `desktop.ini`.
  - The report lists the topmost safe folders, the safe files outside them, and every file or folder that is not safe with its reason. It says plainly that IceDepot did not and will not delete anything.
- New "where did my files go" note: a plain UTF-8 text file the user can save where they choose, with the date, the source folder, the collection, the bucket, the key prefix, how to get files back (with or without IceDepot), and one line per safe file from its local path to its archive key. IceDepot never overwrites an existing file with the note.
- `icedepot archive FOLDER` prints the report at the end of every run, also when there was nothing to upload, using the hashes of this run: it checks each archived file again (size and modified time) against the values read when it was hashed. New `--note PATH` writes the note.
- New command `icedepot report FOLDER` (`--collection`, `--ignore`, `--note PATH`): the same report from the catalog alone, without hashing, signing in or any network call. A file whose size or modified time differs from the catalog is reported as changed; running `icedepot archive` on the folder again re-checks it by hash.
- Catalog schema version 2: batches record the bucket they were archived to (for the note), and aliases record the modified time of the file found at that path (so `report` can check aliases too). Older catalogs are upgraded as before; rows from version 1 have no bucket or alias time, and those aliases are reported as "archived, run archive again to confirm" rather than safe.
- Alias lines in the batch manifest also hold the file's modified time, so a rebuilt catalog keeps it.

## Not in this piece

- A web page for the report (with the archive web page), and the folder picker.
- Checking the bucket again (HeadObject) before listing a file as safe in `report`: the report relies on the verification recorded at upload time. A full objects-vs-catalog check is the integrity audit (4.6, v1.0).
- Cost, thumbnails, catalog snapshots and rebuild, bucket README and `icedepot.json`, keep-awake, and the other items carried from earlier pieces (see `m1-upload-verify`'s proposal).

## Capabilities

### New Capabilities
- `safe-to-delete`: deciding which local files and folders are verified in the archive and unchanged, and the "where did my files go" note.

### Modified Capabilities
- `catalog`: schema version 2 (bucket per batch, modified time per alias).
- `archive-upload`: batches record the bucket; aliases and their manifest lines record the modified time.
- `command-line`: `archive` prints the report and takes `--note`; new `report` command.

## Impact

- New `src/icedepot/core/report.py`; changes to `core/catalog.py` (migration 2, lookups with the recorded times and bucket), `core/archive.py` (bucket and alias time) and `cli/main.py`.
- No new dependency. No AWS permission or setup stack change. `report` makes no network call.
- Safety rules: the report and note only read local files and write one new file where the user asks (opened so an existing file is never replaced). Rule 2 holds: nothing is deleted, moved or trashed. The `test_no_local_deletes.py` check still applies to the new code.
- `docs/SPEC.md` is unchanged: this piece follows 4.1 and 5.1 step 9 as written.
