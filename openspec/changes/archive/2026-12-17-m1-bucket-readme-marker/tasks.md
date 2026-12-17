# Tasks

## 1. Bucket root files

- [x] 1.1 Add `core/bucket_files.py`: read a root file with its ETag, create with `IfNoneMatch="*"`, replace with `IfMatch`, refuse other keys; allow it in `tests/unit/test_no_overwrites.py`; verify in `tests/unit/core/test_bucket_files.py` with moto
- [x] 1.2 Add `core/readme.py`: the README text and `ensure` (write, update an older IceDepot README, keep one without the mark); verify in `tests/unit/core/test_readme.py`
- [x] 1.3 Add `core/marker.py`: `icedepot.json` read and write, device name, lock take, renew, release and remove, catalog block; verify in `tests/unit/core/test_marker.py` (two computers, expired lock, conflict, unreadable file, newer layout)

## 2. Generation

- [x] 2.1 Give new snapshots the next generation in `icedepot-generation`; verify in `tests/unit/core/test_snapshot.py`

## 3. Command line

- [x] 3.1 Take the lock and make sure of the README in `icedepot archive` and `icedepot snapshot`, release with the catalog block, add `icedepot unlock`; verify in the CLI tests
- [x] 3.2 Describe the README, `icedepot.json` and `icedepot unlock` in `README.md`, and the lock duration and `icedepot unlock` in `docs/SPEC.md` (8.1)
- [x] 3.3 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
