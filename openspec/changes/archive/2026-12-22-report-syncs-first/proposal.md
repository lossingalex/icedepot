## Why

The M5/M6 audit (`reviews/m5-m6-audit.md`, finding M3) found that `icedepot report` reads the local catalog and never syncs. Before archive delete (M6), a stale catalog could only miss newer files, the safe direction. Now a file deleted from the archive on another computer stays "verified" here until this computer syncs, so the report lists its local copy as safe to delete. The delete plan has the same gap: paths that another computer recorded for the same content since the last sync are not shown.

## What Changes

- `icedepot report FOLDER` syncs the catalog with the bucket first when signed in, as `icedepot archive` does, then builds the report. **BREAKING** for the old promise that the report never signs in or calls AWS: `--offline` keeps that behaviour.
- When the report cannot sync (not signed in, offline, `--offline`, the sync fails, or another computer holds the lock with changes waiting here), it says when this computer's catalog last matched the bucket, and that files deleted from the archive since then may still be listed as safe.
- `icedepot delete` syncs before making the plan; when the sync fails, it says so and when the catalog last matched the bucket, and goes on.
- The delete page says when the catalog last matched the bucket and points to Sync now on the home page. The page does not sync by itself: on the local web server, syncs run as the server's one run so they never overlap an upload.

- Two low findings of the same audit, on the same command and page: deleting a Live Photo also deletes its video, named in the plan (L2), and the summary says "1 thumbnail or preview" or "3 thumbnails or previews" everywhere (L5).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `command-line`: the report command syncs first when signed in, and gains `--offline`.
- `archive-delete`: the plan is made after a sync (command line) and says when the catalog last matched the bucket (delete page); a Live Photo goes with its video.

## Impact

- `cli/main.py` (`run_report`, `report` command), `cli/delete.py`, `web/delete.py` and `delete.html`, `core/sync.py` (a "last matched" line), tests, README, CHANGELOG.
- No new dependency. Safety rules unchanged; rule 5 holds (the only network calls are to AWS).
