## Why

The catalog does not record which bucket each archived file is in. A person who starts using another bucket (a new region or a new AWS account) gets "already archived" for every file archived in the old bucket: IceDepot uploads nothing to the new bucket, and the safe-to-delete report calls the folder safe to delete. If the old bucket or account is then closed, the only copy is gone. A file must count as archived only in the bucket it is actually in.

## What Changes

- **Catalog version 4.** Every object records its bucket and its region. Keys are unique per bucket, not across the whole catalog, so the same folder can be archived under the same keys in a second bucket. Lookups by key, by path, by SHA-256 and by key prefix take the bucket.
- **Upgrade of existing catalogs (the safe option).** An object gets the bucket of its batch, which IceDepot has recorded since catalog version 2 at the start of every upload, so it is known for certain. An object whose batch has no bucket (batches written by catalog version 1) keeps no bucket and counts as archived in no bucket: it is never "already archived", never the target of a duplicate, and never makes a file safe to delete. The next archive of its folder uploads it under its key; S3 refuses to overwrite an existing object, and IceDepot then finds the same file already stored, checks it and records it in the current bucket without storing a second copy (a file large enough to go up in parts is checked before it is sent; a smaller one is sent once and refused). Nothing is lost and no object is overwritten; the cost is one extra check, and for small files one refused upload, per such file.
- **Plan.** The plan is built for one bucket and names it. Already archived, duplicate of an archived file and the keys to avoid when renaming all look only at that bucket. With no bucket known, nothing counts as archived. The cost estimate follows the plan, so it counts every file the new bucket needs.
- **Upload.** The objects of a batch are recorded in the batch's bucket. A plan made for another bucket is refused before anything is uploaded (the archive page tells the user to plan the folder again).
- **Safe-to-delete report.** A file is safe only when a verified object for its path is in the current bucket. A file archived only in another bucket, or in a bucket the catalog did not record, is listed as not safe with that reason and the advice to archive the folder again.
- **Which bucket is current.** `icedepot archive` and the archive page use the bucket of the sign-in. `icedepot archive --dry-run` and a page plan made before signing in use the bucket the next archive would use: the account of the last bucket archived to, in the region IceDepot would sign in to. `icedepot report` uses the catalog alone (no AWS call), so it checks against the last bucket archived to on this computer and names it.
- **Rebuild and snapshots.** `rebuild-catalog` records everything it finds in the bucket it reads; only that bucket's objects can become `missing` or be matched with its thumbnails. Objects of other buckets that a snapshot holds keep their own bucket.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `catalog`: archived objects record their bucket and region, keys unique per bucket, catalog version 4 and its upgrade, the bucket of the last archive.
- `archive-plan`: the plan is made for one bucket.
- `archive-upload`: objects are recorded in the batch's bucket; a plan for another bucket is refused.
- `archive-page`: a plan made for another bucket is refused at upload.
- `safe-to-delete`: safe only in the current bucket; files archived in another bucket.
- `command-line`: the dry run and the report say which bucket they check.
- `catalog-snapshots`: the rebuild records objects in the bucket it reads.

## Impact

- Code: `core/catalog.py`, `core/plan.py`, `core/archive.py`, `core/report.py`, `core/rebuild.py`, `core/archive_job.py`, `cli/main.py`.
- Catalog upgrade to version 4 in one transaction: the `objects` table is rebuilt to change its unique key (foreign keys are switched off only for that transaction and checked before it commits).
- No new dependency, no IAM change, no AWS call added. The five safety rules hold: local files are only read, and nothing under `data/` is overwritten (an upload to a key that holds an object is still refused by S3).
