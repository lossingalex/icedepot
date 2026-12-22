# Tasks

## 1. Core

- [x] 1.1 `core/sync.py`: `staleness_line(bucket)` from the sync records; tests for never synced and a recorded time

## 2. Report

- [x] 2.1 `cli/main.py`: `run_report` syncs first when signed in (the report's bucket, or the signed-in one), prints the sync lines, else the staleness line; `--offline`. Tests: deleted on another computer (two catalogs in moto) no longer safe; not signed in; sync fails; `--offline` makes no network call (existing tests moved to `--offline`)

## 3. Delete

- [x] 3.1 `cli/delete.py`: sync before the plan; on failure the staleness line, then the plan. Tests: a path recorded on another computer is listed; a failed sync is said
- [x] 3.2 `web/delete.py` and `delete.html`: the staleness line and a link to the home page. Test

- [x] 3.3 `live_photos.videos_of`, the video in the plan, the summary, the web texts for a video that stops the run (L2); one plural for thumbnails and previews (L5). Tests

## 4. Docs and checks

- [x] 4.1 README (report, delete), CHANGELOG; `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Review, archive the change, squash merge on green CI.
