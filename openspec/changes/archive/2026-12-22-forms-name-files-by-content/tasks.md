# Tasks

## 1. Code

- [x] 1.1 `web/shown.py`: the form value of a file, and its lookup by key, SHA-256 and size. Test with a line break in the name
- [x] 1.2 Delete page: plan from the form's file, refuse unless the plan's files are those shown (`archive_delete.fingerprint`). Tests: ids changed by a sync, file gone or changed, a video that appeared since, a form without the fields
- [x] 1.3 Share page and restore basket use the same form value. Tests: ids changed by a sync; a file of another bucket is not shared

## 2. Docs and checks

- [x] 2.1 CHANGELOG; `uv run poe check` and `openspec validate --all --strict` pass
