# Proposal

## Why

An archive of a large folder can run for days on a home connection. While it runs it can fill the upload line, so video calls and other people in the house suffer. Today the only way to free the line is to stop the run and archive the folder again later, which also restarts any large file from its first part. SPEC 4.1 plans pause, resume and a bandwidth limit for v0.5 (M5).

## What Changes

- **Upload speed limit.** Uploads of originals can be held to a speed in megabits per second (Mbit/s, the unit internet plans use), from 0.1 to 10,000. The bytes of each upload request are sent in small blocks at that pace, so the line is never filled, even during one 64 MiB part. Thumbnails, previews and manifests, a small share of the bytes, are not paced. No limit by default.
- **Pause and resume.** A running upload can be paused and resumed. A pause takes effect before the next file or the next 64 MiB part of a large file, so no request is left half sent (S3 drops a request that waits too long). A large file paused between parts keeps its unfinished upload open, and resuming carries on from the next part. Stopping a paused run resumes it first, so Stop still ends after the current file. The archive lock stays renewed while paused.
- **Command line.** `icedepot archive FOLDER --speed-limit 10` limits the speed. In a terminal, pressing Enter pauses the upload and pressing Enter again resumes it; the command says so when the uploads start. Ctrl+C still stops, and running the same command again still carries on (this already exists and does not change).
- **Archive page.** While an upload runs, a "Pause" button (then "Resume") sits next to "Stop", and the page says when the run is paused. A speed limit field is on the confirmation step and while the upload runs; a new value applies to the next block sent. A value that is not a number in range leaves the limit unchanged and says why.
- **Core.** A new `core/pacing.py` holds a thread-safe `Pacer` (pause, resume, wait while paused, and a byte budget per second) and a paced reader for request bodies. `archive.carry_out` and `storage.upload` take an optional pacer.

### Out of scope

Apple Photos import, chunked mode and the background service (the rest of M5) are separate changes. The limit is not saved in settings: it applies to the run it is set for. Pausing does not let the computer sleep. A pause longer than 7 days loses the unfinished upload of a large file to the bucket's lifecycle rule; that file then fails and the next run sends it again.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `archive-upload`: pause and a speed limit during a run.
- `archive-page`: Pause, Resume and the speed limit field.
- `command-line`: `--speed-limit` and Enter to pause.

## Impact

- New `src/icedepot/core/pacing.py`; `core/storage.py` (`upload` paces bodies and waits between parts), `core/archive.py` (waits before each file), `core/archive_job.py` (pause, resume and limit of a job), `web/archive.py` and `templates/archive_run.html`, `cli/main.py`.
- Tests for the pacer, paced uploads in moto, the job, the page routes and the CLI option.
- README, CHANGELOG. `docs/SPEC.md` unchanged: the plan already lists this for v0.5.
- No new dependency. Safety rules unchanged: no local file is written or removed, nothing new is written to the bucket.
- Not tried on a real connection: the pace is checked with a fake clock, and the upload with moto.
