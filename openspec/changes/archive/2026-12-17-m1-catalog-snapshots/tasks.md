# Tasks

## 1. Catalog

- [x] 1.1 Add catalog copies to bytes and to a new file, opening from bytes with the checks and integrity check, an empty in-memory catalog, loading another catalog's content into the open file, and the queries the rebuild needs; verify in `tests/unit/core/test_catalog.py`

## 2. Snapshots

- [x] 2.1 Add `core/snapshot.py`: key, save (gzip, metadata, never overwrite), skip when unchanged, keep the newest 30, list and read snapshots with checks; verify in `tests/unit/core/test_snapshot.py` with moto

## 3. Rebuild

- [x] 3.1 Add `core/rebuild.py`: base snapshot or empty, manifests not yet in the base, aliases, recovery from object metadata, missing objects, thumbnails by content; verify in `tests/unit/core/test_rebuild.py` with moto (lost catalog, damaged snapshot, stopped run, missing object, bad manifest line, object without metadata, bucket unchanged)

## 4. Command line

- [x] 4.1 Save a snapshot at the end of `icedepot archive`, add `icedepot snapshot` and `icedepot rebuild-catalog`, fix the doubled thumbnail lines; verify in the CLI tests
- [x] 4.2 Describe snapshots and the rebuild in `README.md`, and the snapshot name in `docs/SPEC.md` (7)
- [x] 4.3 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
