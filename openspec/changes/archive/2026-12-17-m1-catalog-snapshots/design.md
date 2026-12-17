# Design

## Context

See proposal.md for why. What exists: `archive.carry_out` writes the batch manifest `_manifests/<batch-id>.jsonl.gz` (object lines with media and thumbnails, alias lines) and records objects, aliases, batches, media and thumbnails in the catalog (version 3). `storage` writes every object with `IfNoneMatch="*"`. Every original under `data/` carries `icedepot-sha256`, `icedepot-mtime`, `icedepot-batch` and, for photos and videos with a date of their own, `icedepot-captured`. `IceDepotUser` may list the bucket, read and write objects, and delete under `_catalog/` and `_restores/`.

## Goals / Non-Goals

**Goals:**
- A copy of the catalog in the bucket after every archive, so losing the computer loses nothing.
- A catalog that can be rebuilt from the bucket alone, even with no snapshot at all.
- Never lose a catalog: the one being replaced is kept.

**Non-Goals:**
- Sync between computers (8.1) and `icedepot.json` (see proposal).
- Speed on very large archives: the catalog is copied in memory (see risks).

## Decisions

**1. Snapshot key.** `_catalog/catalog-<YYYYMMDDTHHMMSSZ>-<6 hex>.sqlite.gz`, UTC. Names sort by time. Only keys that match this pattern exactly are treated as snapshots: anything else under `_catalog/` is left alone.

**2. Snapshot content.** `sqlite3.Connection.serialize()` of the open catalog gives a consistent image of the file in one call (no copy of a file being written). It is compressed with gzip (`mtime=0`). Object: `STANDARD`, `application/gzip`, CRC64NVME checksum, `IfNoneMatch="*"`, metadata `icedepot-sha256` (of the uncompressed image), `icedepot-catalog-version`, `icedepot-objects` and `icedepot-schema`.

**3. When.** `run_archive` saves a snapshot at the end of every run that opened the catalog for writing: after the uploads and the safe-to-delete report, and after the report alone when there was nothing to upload (it records confirmed times). A dry run, `icedepot report` and a refused confirmation write nothing, so they save nothing. `icedepot snapshot` saves one on demand.

**4. Unchanged catalog.** Before saving, the newest snapshot's `icedepot-sha256` is read with HeadObject. Same value: nothing is saved, and the command says the newest snapshot is already up to date. SQLite raises its change counter on every write, so any write gives a new snapshot; repeated runs with no change give none.

**5. Keeping 30.** After a save, snapshots beyond the newest 30 are removed with DeleteObject, oldest first. The bucket is versioned, so each removal leaves a noncurrent version that the `_catalog/` lifecycle rule expires after 30 days. A removal that fails is reported and does not undo the save. Rule 3 is kept by construction: the delete function refuses any key that is not a snapshot name under `_catalog/`.

**6. Save failures.** In `run_archive`, a snapshot that cannot be saved prints "Catalog snapshot not saved: <reason>. Run `icedepot snapshot` to save one." on the error stream. The exit status of the archive does not change: the files are archived and verified, and the manifest still makes the catalog rebuildable.

**7. Reading a snapshot.** GetObject, gunzip (a body that is not gzip, or larger than 4 GB once uncompressed, is refused), then `Connection.deserialize()` into an in-memory database. The image is checked like a file: IceDepot's application ID, a schema version this IceDepot knows, and `PRAGMA integrity_check` = `ok`. An older version is upgraded in memory.

**8. Rebuild order.** One function, `rebuild.rebuild(s3, bucket, ...)`, returns the new in-memory catalog and a result:
1. Base: the snapshot named with `--snapshot` (any problem stops the rebuild), else the newest snapshot that passes the checks, trying older ones in turn (each problem is listed), else an empty catalog. `--from-manifests` skips snapshots.
2. List `data/`, `_manifests/` and `_thumbs/` once each (ListObjectsV2, 1,000 keys per request).
3. Manifests in name order (batch IDs sort by time), skipping batches already in the base. Each manifest becomes a batch row: its ID, the collection of its first line, the bucket, the start time read from the batch ID, the file count and bytes of its object lines, source `(rebuilt from the bucket)` and a report `{"rebuilt_from": "<manifest key>"}`. Object lines whose key is not in the catalog become verified objects with their size, SHA-256, modified time, CRC64NVME, version ID, storage class and batch, and their media and thumbnail rows. A line with a missing or wrong field, or an unreadable manifest, is listed and skipped. Alias lines are added after all object lines, so an alias of an object from a later manifest is found too.
4. Keys under `data/` that are not in the catalog: HeadObject each. With a 64-hex `icedepot-sha256` and the size from the listing, the object is recorded as verified (S3 checked its CRC64NVME on arrival, and IceDepot only completes an upload whose bytes have that SHA-256). Collection and relative path come from the key (`data/<collection>/<path>`), the modified time from `icedepot-mtime`, the batch from `icedepot-batch` (a batch row is added when missing, with report `{"rebuilt_from": "object metadata"}`). A photo or video gets a media row with `icedepot-captured`, or the modified time as a file date. Objects without `icedepot-sha256` are listed and not recorded.
5. Objects recorded as verified whose key is not under `data/` become `missing`, and are listed.
6. For every object with no thumbnail rows, `_thumbs/<sha[0:2]>/<sha>/<variant>.webp` (or `.mp4`) found in the listing is recorded, for the variants `s256`, `p1600`, `poster` and `clip480`.

**9. Replacing the local catalog.** The command opens the local catalog for writing (`open_catalog`, so a leftover journal is recovered and an unusable file gets the usual message). If it holds any object or batch, it asks "Replace the local catalog (N objects) with the rebuilt one (M objects)? The current one is kept as <path>." (`--yes` skips this). It copies the current catalog to `catalog-before-rebuild-<YYYYMMDDTHHMMSSZ>.sqlite` in the same folder (SQLite backup into a new file, never over an existing one), then `rebuilt.backup(local)` writes the new content into the open file in one transaction. No file is moved, renamed or deleted, so the "no local deletes" test needs no exception.

**10. Command output and status.** `rebuild-catalog` prints the base (snapshot key or "no snapshot"), the counts (manifests read, objects, aliases, recovered from metadata, thumbnails matched) and lists the problems, unrecoverable objects and missing objects. It exits with 1 when any of those lists is not empty or the user says no, else 0. It needs a signed-in, ready connection; bucket health warnings do not stop it, as it only reads the bucket.

## Risks / Trade-offs

- [Memory on very large catalogs] → `serialize` and gzip hold the catalog in memory. A catalog of 100,000 files is in the tens of MB. Streaming through a temporary file can come later if needed.
- [Rebuilt rows are less detailed] → source folder, source path and upload time are not in manifests, so they stay empty in a rebuild from manifests. A renamed key's relative path is the renamed one when recovered from metadata. Neither affects the safe-to-delete report, which uses keys, paths, sizes and modified times.
- [A stale snapshot chosen] → the newest snapshot is the base, then manifests newer than it are added, so a run that stopped before its snapshot is still covered.
- [Cost] → one PUT and one LIST per archive run, one HeadObject per object missing from manifests during a rebuild; fractions of a cent.
