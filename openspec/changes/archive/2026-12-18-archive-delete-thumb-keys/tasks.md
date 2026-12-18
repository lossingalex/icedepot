# Tasks

## 1. Key check

- [x] 1.1 `core/storage.py`: `is_thumbnail_key(sha256, variant, key)`; unit tests for each variant, a `data/` key, a wrong prefix, a wrong extension and an unknown variant

## 2. Delete

- [x] 2.1 `core/archive_delete.py` `plan`: derive keys from the SHA-256 and variant, put other recorded keys in `Planned.refused`; summary names them, plural "thumbnails or previews"; tests with a planted `data/` key and an unknown variant
- [x] 2.2 `core/archive_delete.py` `delete`: before the deletion record, refuse a key outside `data/`, a thumbnail key outside the file's own `_thumbs/` folder, and a stored object whose SHA-256 or size differs or cannot be checked; tests that nothing is written or deleted in each case, and that a missing object passes

## 3. Rows coming in

- [x] 3.1 `core/catalog.py` `replace_bucket`: leave out non-standard thumbnail rows and return them; `core/sync.py` shows them as warnings, `icedepot rebuild-catalog` prints them; tests for a planted row through a downloaded snapshot
- [x] 3.2 `core/rebuild.py`: skip and list manifest thumbnail entries with a non-standard key; match `_thumbs/` objects only at the standard key; tests for a planted manifest line (also through `rebuild --from-manifests`) and a wrong extension

## 4. End to end and docs

- [x] 4.1 moto test of the audit's scenario: a second computer plants `data/photos/b.jpg` as a thumbnail of `a.jpg` through a snapshot and through a manifest; deleting `a.jpg` leaves every version of `b.jpg`, and the plan names the refused key
- [x] 4.2 `docs/aws-access.md` (what a stolen everyday sign-in can still do), `CHANGELOG.md`; `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Review, archive the change, squash merge on green CI.
