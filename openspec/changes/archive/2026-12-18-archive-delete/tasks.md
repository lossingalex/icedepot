# Tasks

## 1. Core

- [x] 1.1 `catalog.remove_object` (one transaction, keeps the run), `upload_time`, `alias_paths`, `content_kept_elsewhere`
- [x] 1.2 `auth.admin_client` and `AdminUnavailable`, with a plain text when MFA is needed
- [x] 1.3 `core/deletions.py`: read the deletion records
- [x] 1.4 `core/archive_delete.py`: plan with the early-deletion charge, deletion record, every version, thumbnails, catalog, `run` with the lock and a snapshot
- [x] 1.5 Rebuild and merge leave out files named in deletion records

## 2. Command line and page

- [x] 2.1 `icedepot delete KEY...` with the typed confirmation
- [x] 2.2 Delete page and the Delete link in the lightbox

## 3. Tests and docs

- [x] 3.1 Tests: core, command, page, catalog, template rights, safety test for bucket deletes
- [x] 3.2 Bucket README, README, CHANGELOG, `docs/aws-access.md`, `docs/SPEC.md`
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
