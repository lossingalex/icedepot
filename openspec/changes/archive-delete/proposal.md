# Proposal

## Why

SPEC 4.4 plans "Delete from the archive" for v1.0 (M6): admin role only, removing the object, its thumbnails and previews under `_thumbs/` and its catalog entry, and always asking first, with what will be deleted and the 180-day early-deletion charge. Today the only way to delete an archived file is the AWS console, which IceDepot does not know about: its catalog still lists the file, and a rebuild shows it as missing.

## What Changes

- **Core.** A new `core/archive_delete.py` plans a delete from the catalog alone (the files, their other recorded paths, the thumbnails that go, the early-deletion charge) and carries it out only when told the person confirmed. It writes a deletion record first, then for each file removes every version and delete marker of its key under `data/`, then its thumbnails and previews, then its catalog records. It stops at the first failure and says which files were not deleted. `run` takes the archive lock, saves a catalog snapshot afterwards and releases the lock.
- **Every version goes.** The bucket is versioned, and its lifecycle keeps old versions under `data/` 180 days, so a plain delete would keep the file, and its storage charge, for 180 more days. The delete removes all versions, so storage stops at once.
- **Admin role.** The deletes go through `IceDepotAdmin`, which needs a sign-in with MFA in the last 12 hours. A new `auth.admin_client` assumes it and explains a refusal in plain words. It is checked before the question, so nobody confirms a delete that cannot be done. The everyday role still cannot delete anything under `data/` or `_thumbs/`.
- **Deletion records.** Manifests are never replaced, so they still list a deleted file. Before deleting, IceDepot writes `_deletions/<UTC timestamp>-<6 hex>.json` with the everyday role and `If-None-Match: *`: the keys, sizes and SHA-256 of the files, the time and the computer. A catalog rebuild, and the merge that sync does, leave out a key that a record names and `data/` no longer holds, instead of marking it missing.
- **Shared thumbnails.** Thumbnails are named by content. When another file of the bucket in the catalog has the same SHA-256, its thumbnails stay.
- **Early-deletion charge.** Deep Archive bills at least 180 days. The charge shown is the storage of the days left, per file, from its upload time (else its run's start; with neither, the whole 180 days, so the estimate errs high), including the per-object overhead, with the bundled prices. In a region without bundled prices, the page says it cannot estimate the charge.
- **Confirmation.** `icedepot delete KEY...` shows the plan and the charge, then asks the person to type `delete`; any other answer deletes nothing, and there is no option to skip the question. The gallery's large view gets a Delete link to a page that shows the same and deletes only when the form carries the CSRF token and the typed word `delete`.
- **Refused cases.** A key not in the catalog for the signed-in bucket, or still being uploaded, is refused before anything is written. A file the catalog already marks missing can be deleted: only its records and thumbnails go, with no charge.

### Choices

- Files by key only. Deleting a whole folder or a search result at once is left for later, and so is pairing the two files of a Live Photo: each key is named.
- Restore baskets that list a deleted file are left as they are (their next status check reports it).
- A refused or failed delete leaves the deletion record in place: it only names files, and a record whose key is still in `data/` changes nothing.

### Existing stacks

No template change. `IceDepotAdmin` already allows `s3:ListBucketVersions`, `s3:DeleteObject` and `s3:DeleteObjectVersion` on the bucket, the everyday role may already write `_deletions/` (it writes everything but `data/` and `_manifests/` freely, and those with `If-None-Match`), and the bucket policy denies no delete. Stacks made from the current template need no update.

## Capabilities

### New Capabilities

- `archive-delete`: plan, confirm and carry out a delete from the archive.

### Modified Capabilities

- `command-line`: `icedepot delete`.
- `archive-browsing`: the Delete link in the lightbox.
- `catalog-snapshots`: rebuild leaves out files named in deletion records.
- `bucket-files`: the bucket README lists `_deletions/`.

## Impact

- New `core/archive_delete.py`, `core/deletions.py`, `cli/delete.py`, `web/delete.py`, `templates/delete.html`. Changed: `core/auth.py` (`admin_client`), `core/catalog.py` (`remove_object`, `upload_time`, `alias_paths`, `content_kept_elsewhere`), `core/rebuild.py`, `core/readme.py`, `cli/main.py`, `web/app.py`, `templates/_grid.html`, `static/lightbox.js`.
- Tests for the plan, charge, confirmation, every version and thumbnail deleted, shared thumbnails, the record, failures, the lock and snapshot, rebuild and merge, the admin role, the command, the page, the template's rights, and a new safety test that keeps bucket deletes in known places and checks the confirmation comes first.
- README, CHANGELOG, `docs/aws-access.md`, and `docs/SPEC.md` (bucket layout gains `_deletions/`, decision log).
- No new dependency. Safety rule 2 unchanged (no local file is touched); rule 3's exception is this feature, and it asks first.
- Not tried for real: assuming `IceDepotAdmin` with MFA, deleting versions in Deep Archive, the real early-deletion charge on the bill, the page in a real browser, and a rebuild on a real bucket.
