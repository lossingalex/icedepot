## Why

The full audit of `main` at `825e4dd` found that when two computers archive to one bucket, the second run's catalog snapshot drops the first run's files from both catalogs (reproduced in moto):

- After uploading, an archive run saves its local catalog as the bucket's snapshot without checking whether another computer saved a newer one since this computer last synced. `icedepot archive` syncs once before hashing, which can be hours before the upload, and the archive page never syncs before planning.
- On its next sync, the first computer sees its own catalog unchanged and the bucket's changed, so it downloads the second computer's catalog over its own. Its batch is then in no catalog: the files are safe in S3 and in `_manifests/`, but the report, gallery, search and restore basket no longer show them.
- A snapshot holds the whole local catalog, with every bucket's rows, and a download replaces the whole local catalog. On a computer that uses two buckets, a sync in one bucket drops the other bucket's rows, and one bucket's file names, paths and places are copied into the other bucket's `_catalog/`.

## What Changes

- **Merge before a snapshot under the lock.** Every snapshot saved under the archive lock (after an archive run on the command line or the page, the "nothing to upload" path, and `icedepot snapshot`) first compares the bucket's catalog with this computer's sync record. When they differ, it merges first, exactly as a sync does when both sides changed (rebuild from the local catalog plus the bucket's manifests, keeping a copy of the old local catalog), then saves the merged catalog.
- **Lost lock.** When the archive lock was taken over by another run while this one worked, no snapshot is saved and the run says so; the next sync brings both sides together.
- **The archive page syncs before planning**, as `icedepot archive` already does, when the sign-in is ready. A failed sync, or one left for later, is a warning; the plan goes on with this computer's catalog.
- **Snapshots hold one bucket.** A snapshot holds only the rows of the bucket it is saved in: that bucket's objects with their aliases, media and thumbnails, and their batches. The sync record and the "unchanged" check use the SHA-256 of that bucket's part of the catalog, made the same way every time, so a change in another bucket does not count as a change here.
- **Downloads, merges and `rebuild-catalog` replace one bucket's rows.** The local rows of that bucket are replaced in one transaction; rows of other buckets (and objects with no bucket) are kept. Object ids are kept where they are free. Older snapshots that hold several buckets still work: only the rows of the bucket being synced are taken from them.

## Safety rules

- Rule 2: no local file is deleted, moved or renamed. The catalog is changed in place (one transaction) and a merge still keeps a copy of the old catalog, as before.
- Rule 3: nothing under `data/` or `_manifests/` is written or deleted. A merge only lists and reads the bucket; the only writes are the snapshot under `_catalog/` and `icedepot.json`, as before.
- Rules 4 and 5 are not affected.

## Capabilities

### Modified Capabilities

- `catalog`: one bucket's part of the catalog as a new catalog, and replacing one bucket's rows.
- `catalog-snapshots`: a snapshot holds the rows of its bucket only.
- `catalog-sync`: the sync record and change check per bucket, downloads and merges replace one bucket's rows, other buckets are kept, merge before every snapshot under the lock, lost lock.
- `archive-page`: the plan syncs the catalog first when signed in.
- `command-line`: `rebuild-catalog` replaces the rebuilt bucket's records only.

## Impact

- Code: `core/catalog.py` (bucket copy, replace bucket rows), `core/snapshot.py`, `core/sync.py` (`save_under_lock`), `core/archive_job.py`, `cli/main.py`.
- Tests: moto scenario from the audit (two computers, one bucket: both catalogs end with `seed`, `b1` and `b2`), two buckets on one computer, lost lock, page plan sync, rebuild with two buckets.
- No new dependency, no catalog schema change, no bucket layout change, no setup stack change.
