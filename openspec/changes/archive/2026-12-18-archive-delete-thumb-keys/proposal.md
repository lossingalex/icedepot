## Why

The M5/M6 audit (`reviews/m5-m6-audit.md`, finding H1) found that archive delete removes every key the catalog lists as a file's thumbnails, as it is. Those rows also come from the bucket (a downloaded snapshot, or manifest lines read by a merge or rebuild), and a stolen everyday sign-in can write both. A planted row naming another file's `data/` key makes the owner's next delete remove that other original, every version, while every catalog still calls it verified and the report calls its local copy safe to delete. This breaks the promise in `docs/aws-access.md` that a stolen everyday sign-in cannot lose anything archived.

## What Changes

- The delete plan works out the thumbnail and preview keys from the file's SHA-256 and the variant (`_thumbs/<sha[0:2]>/<sha>/<variant>.<ext>`), the way the gallery and share links already check them. A recorded key that is not the standard one for its file, or an unknown variant, is never deleted: the plan names it.
- Before writing the deletion record, the delete checks every planned file: its key must be under `data/`, each thumbnail key under the file's own `_thumbs/<sha[0:2]>/<sha>/`, and the object in the bucket must have the catalog's SHA-256 and size. If any check fails, nothing is written or deleted.
- Thumbnail rows whose key is not the standard one for their file are dropped when one bucket's records are replaced (sync download, sync merge, rebuild-catalog) and listed as warnings. A rebuild skips and lists such manifest lines, and matches thumbnails found under `_thumbs/` only at their exact standard key.
- The plan's summary says "thumbnails or previews" with the right plural.
- `docs/aws-access.md` says what a stolen everyday sign-in can still do and why it cannot make a delete remove another file.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `archive-delete`: the plan derives thumbnail keys from content and names unexpected ones; the delete checks keys and the stored object before anything is written.
- `catalog`: replacing one bucket's records drops thumbnail records with a non-standard key and reports them.
- `catalog-snapshots`: a rebuild skips manifest thumbnail lines with a non-standard key, and matches `_thumbs/` objects only at the standard key.

## Impact

- `core/archive_delete.py`, `core/catalog.py` (`replace_bucket`), `core/rebuild.py`, `core/storage.py` (a key check), `core/sync.py` and `cli/main.py` (warnings), tests, `docs/aws-access.md`, `CHANGELOG.md`.
- Safety rule 3 gets stronger: the admin delete can no longer reach a `data/` key other than the one the person chose. No new dependency, no change to the setup template.
- One extra HEAD request per file before a delete.
