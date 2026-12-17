# Proposal

## Why

The catalog is one SQLite file on one computer. If that computer is lost, or the file is damaged, IceDepot no longer knows what it archived, and the safe-to-delete report stops working. `docs/SPEC.md` asks for a catalog snapshot in S3 after every session and a command that rebuilds the catalog from the bucket (4.6, 5.1 step 8, 7 and 8). The M1 exit criteria end with "catalog rebuildable" (14). This change is that piece.

## What Changes

- **Snapshots.** After every archive run that wrote to the catalog, IceDepot saves a gzip copy of the catalog to `_catalog/catalog-<UTC time>-<6 hex>.sqlite.gz` in `STANDARD`, with a CRC64NVME checksum, never overwriting. The object metadata holds the SHA-256 of the catalog file, its schema version and its object count. When the catalog has not changed since the newest snapshot (same SHA-256), no new snapshot is saved. The newest 30 snapshots are kept; older ones are removed (only keys that match the snapshot name, only under `_catalog/`). A snapshot that cannot be saved never fails the archive: the summary says so and how to save one later.
- **`icedepot snapshot`.** Saves a snapshot now, with the same rules.
- **`icedepot rebuild-catalog`.** Builds a new catalog from the bucket, in memory first:
  1. Start from the newest snapshot that can be read and checked (or the one named with `--snapshot KEY`), or from an empty catalog with `--from-manifests` or when there is no usable snapshot.
  2. Read every manifest in `_manifests/` whose batch is not in the catalog yet: its objects (as verified, with their media and thumbnails) and its aliases.
  3. List `data/`. An object in no manifest (a run that stopped between the upload and the manifest) is recovered from its object metadata (`icedepot-sha256`, `icedepot-mtime`, `icedepot-batch`, `icedepot-captured`). An object without `icedepot-sha256` is listed and left out.
  4. An object recorded as verified that is not in `data/` any more is marked `missing`, and listed.
  5. Thumbnails in `_thumbs/` are matched by SHA-256 to objects that have none recorded.
  It prints what it found, then replaces the local catalog after the user confirms (`--yes` skips the question). The current catalog is first copied to `catalog-before-rebuild-<UTC time>.sqlite` next to it and never deleted ("before risky operations", SPEC 8). It only reads the bucket.
- **Catalog.** New functions to copy the catalog to bytes or to a new file, open a catalog from bytes (checked like a file), and load another catalog's content into the open one in one step.

## Not in this piece

- `icedepot.json`, generation numbers and the write lock (SPEC 8.1): the "bucket README and `icedepot.json`" piece, then catalog sync between computers in M2. Snapshots are only saved and used by `rebuild-catalog` here; IceDepot does not download one on start.
- A web page for snapshots or the rebuild.
- Tags, notes and favorites: they do not exist yet, so there is nothing to merge.

## Capabilities

### New Capabilities
- `catalog-snapshots`: where and when snapshots are saved, which are kept, and how the catalog is rebuilt from snapshots, manifests and object metadata.

### Modified Capabilities
- `catalog`: catalog copies to bytes and to a new file, opening a catalog from bytes, and replacing the content of the open catalog.
- `command-line`: the snapshot line in the archive summary, and the `snapshot` and `rebuild-catalog` commands.

## Impact

- New `src/icedepot/core/snapshot.py` and `src/icedepot/core/rebuild.py`; changes to `core/catalog.py`, `cli/main.py` and `README.md`. Tests with moto and temporary folders.
- No new dependency. No AWS permission or setup stack change: `IceDepotUser` can already list the bucket, read and write objects, and delete under `_catalog/` (`TidyCatalogAndBaskets`). `_catalog/` already has its lifecycle rule, so removed snapshots stay as noncurrent versions for 30 days.
- Safety rules: rule 2 holds (no local file is deleted, moved or renamed: the rebuilt catalog is written into the existing file through SQLite's backup, after a copy of the old one is saved next to it). Rule 3 holds: snapshots are written with "only if absent", and the only delete is of old snapshots under `_catalog/`; nothing under `data/` is written or deleted. Rule 4 and 5 hold.
- Fixes a small slip from the thumbnails piece: the archive summary printed the thumbnail lines twice.
- `docs/SPEC.md`: one line of the bucket layout (7) changes. Snapshot names add 6 random hex characters after the time, as batch IDs do, so two saves in the same second never collide. The rest follows 7 and 8 as written.
