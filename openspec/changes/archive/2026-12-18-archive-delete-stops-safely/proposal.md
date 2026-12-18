## Why

The M5/M6 audit (`reviews/m5-m6-audit.md`, finding M2) found that archive delete removes a file's original first, then its thumbnails, and only then its catalog records. When a thumbnail delete fails (any S3 or network error), the catalog update fails, or Ctrl+C lands in between, the run stops with the original gone for good while the catalog still records it as verified. The report then lists the local copy as safe to delete, the next archive run plans it as "already archived" so it is never uploaded again, and the message ("Deleted 0 files", "stopped at …") reads as if the file were still archived. No snapshot is saved either.

## What Changes

- Before removing a file's original, IceDepot marks it missing in the catalog. A run stopped at any point after that (error or Ctrl+C) never leaves a removed original recorded as verified: the report does not call it safe to delete and the next archive uploads it again.
- When the original could not be removed and it is still in the bucket unchanged, its earlier status comes back; when part of it may be gone, it stays missing and the message says so.
- As soon as every version of the original is gone, its catalog records are removed, before the thumbnails and previews.
- A thumbnail or preview that cannot be removed no longer stops the run: the file counts as deleted, and the leftover key is listed (it holds no original, only a small picture of a deleted file).
- When the catalog records cannot be removed after the original is gone, the file counts as deleted, the message says its original was removed and its records are marked missing, and the run stops.
- A catalog snapshot is saved whenever the catalog changed, also when the run stopped on an error part way (after Ctrl+C the next sync uploads the change).
- Inside the lock, each planned file is looked up again by key and must still have the planned SHA-256 and size, so a sync while the person confirms (which can change catalog ids) cannot make the delete update another file's records.
- The command line and the delete page say which originals were removed, which were not, and which thumbnails are left.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `archive-delete`: the order of the steps for each file, what a stop leaves in the catalog, leftover thumbnails, and when a snapshot is saved.

## Impact

- `core/archive_delete.py` (`delete`, `DeleteResult`, `_delete_and_save`), `cli/delete.py`, `web/delete.py` and `web/templates/delete.html` (messages), tests, `CHANGELOG.md`.
- Safety rule 3 unchanged (only the planned keys are removed). No new dependency, no change to the setup template.
