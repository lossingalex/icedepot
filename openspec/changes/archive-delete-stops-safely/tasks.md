# Tasks

## 1. Core

- [x] 1.1 `core/archive_delete.py` `delete`: mark missing before the S3 delete; on a refused original, HEAD and put verified back only when intact; remove records before thumbnails; thumbnail failures go to `leftovers`; a catalog failure after the original is gone counts as deleted and stops; `changed` flag. Tests: thumbnail refused, `remove_object` raises, original refused (intact and partly deleted), interrupt after the original is gone (catalog says missing)
- [x] 1.2 `_delete_and_save` saves a snapshot when `changed`; test that a stopped run saves one
- [x] 1.3 `as_recorded_now`: inside the lock, look each planned file up again by key (same SHA-256 and size) and use its current id; thumbnails of a deleted file are listed as leftovers when its records cannot be removed. Tests: ids changed by a sync after the plan, content changed since the plan, leftovers on a catalog failure

## 2. Messages

- [x] 2.1 `cli/delete.py`: deleted files, leftovers, and a stop that says whether the original was removed; tests
- [x] 2.2 `web/delete.py` and `delete.html`: leftovers on the done page, partly deleted on the stopped page; tests

## 3. Docs and checks

- [x] 3.1 `CHANGELOG.md`; `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Review, archive the change, squash merge on green CI.
