# Proposal

## Why

A review of `main` found two ways an archive run could end without its records:

1. A photo or video whose modified time is around or before 1 January 1970 (some cameras and old files have such dates) made the run crash on Windows. The file date was converted with the system's time functions, which refuse such times on Windows. The error was not caught, so the run ended at once: no manifest was written and the batch was never finished. The Windows CI on `main` failed for the same reason.
2. Stopping `icedepot serve` (Ctrl+C) during an upload started from the archive page ended the program at once. The upload ran in a background thread that was simply dropped: no manifest for the files already verified, the batch left unfinished, and the bucket's write lock (`icedepot.json`) held until it expired 15 minutes later.

## What Changes

- **File dates never fail.** The modified time is counted from 1970 in UTC, which works for any date on every system, then shown in the computer's time zone. When the computer cannot give its time zone's offset for that date, the offset it has today is used, and failing that, UTC.
- **Media problems never stop a file.** Any error while reading a file's media metadata or making its thumbnails is kept as the file's thumbnail problem; the file is still uploaded and verified.
- **An unexpected error still closes the run.** If a run ends on an error it did not expect, it still writes the manifest of the files already verified and finishes the batch, then reports the error.
- **Stopping the server lets a page run end cleanly.** When the server stops while a page run is under way, IceDepot asks the run to stop after the current file and waits for it: the manifest is written, the batch finished, the report and snapshot made, and the lock released. The terminal says so. A second Ctrl+C quits at once.
- **A later run finishes a run that was cut off.** If the program was closed or crashed before a run's last step, the next archive run of the same bucket (with files to upload or not) writes the missing manifest from the catalog, unless the bucket already has it, and finishes the batch, marked as stopped and recovered. A manifest that cannot be written is tried again next time. The command line and the archive page say what was finished.

## Not in this piece

- Stopping in the middle of a large file. A stop still waits for the current file, so the wait can be long for a very large file on a slow connection; a second Ctrl+C quits at once, and the next run finishes the records.
- Reading the batch named in each object's own metadata for a recovered manifest: the catalog does not keep it, so `uploaded_in_batch` is the batch itself.

## Capabilities

### Modified Capabilities
- `archive-upload`: stopping a run (also on an unexpected error), and finishing runs left unfinished.
- `thumbnails`: the file date for any modified time, and media errors never stopping an archive.
- `command-line`: what `icedepot serve` does with a run under way when it stops, and what `icedepot archive` says about runs it finished.

## Impact

- Changes to `core/media.py`, `core/archive.py`, `core/catalog.py` (read-only queries: unfinished batches, verified objects and aliases of a batch), `core/archive_job.py`, `web/archive.py` and `cli/main.py`, with tests. moto and temporary folders only.
- No new dependency. No catalog schema change: an unfinished batch is one with no finish time and no report (batches recorded by a catalog rebuild always have a report).
- Safety rules: rule 2 holds (local files are only read). Rule 3 holds: a manifest is written with `If-None-Match`, so an existing one is never overwritten, and nothing under `data/` is written by the recovery. Rules 4 and 5 hold.
- `docs/SPEC.md` is not changed: this makes the existing plan (5.1, stop and carry on) hold in more cases.
