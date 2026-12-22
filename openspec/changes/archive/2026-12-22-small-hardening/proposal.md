## Why

Four low findings of the M5/M6 audit (`reviews/m5-m6-audit.md`) are still open: the audit page shows raw error texts, which can hold a role's ARN or a path (L3); column names read from a downloaded catalog snapshot become part of SQL statements (L4); on Windows, ffmpeg and PowerShell open a console window while IceDepot runs as the background service (L7); and a run whose archive lock was taken over by another computer goes on uploading (L8).

## What Changes

- The audit page shows fixed texts; the details go to the server's log (L3).
- The catalog uses its own schema's column names in every statement and refuses a snapshot whose tables have other columns (L4).
- Console programs are started without a window on Windows (L7).
- `icedepot archive`, chunked mode and the archive page check before each file, before each chunk and while waiting for space whether the lock was lost, stop, and say so (L8).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `integrity-audit`: fixed error texts on the page.
- `catalog-snapshots`: a snapshot with other columns is refused.
- `background-service`: no console windows on Windows.
- `bucket-files`: a lost lock stops the run.

## Impact

- `web/audit.py`, `core/catalog.py`, a new `core/processes.py`, `core/media.py`, `core/service.py`, `web/archive.py`, `core/marker.py`, `core/archive_job.py`, `cli/main.py`, tests, CHANGELOG. No new dependency.
