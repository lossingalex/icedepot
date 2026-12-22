## Why

The archive pages said everything at once: a long list of counts, a long sentence before the upload button, a page that blinked every two seconds, and no idea of the time left. Third step of the agreed redesign (2026-12-22): one thing at a time, in four steps.

## What Changes

- The archive flow is shown as four steps: Choose, Review, Upload, Clean up.
- **Choose** has one main button for the system's folder dialog (or IceDepot's browser). The name and the preview choices are folded away. Folders archived before that are still on the computer are listed, to add their new files.
- **Review** shows three numbers (to upload, already archived, copies), a bar with their share of the folder, and a cost card. The upload button names the number of files and the price.
- **Upload** shows the bytes sent, including the part of a large file already sent, and the time left. With JavaScript, only that part of the page changes (htmx); without it, the page reloads as before.
- **Clean up** says what is safe to delete first, with the note to download and a button that shows the folder in the Finder or in File Explorer. IceDepot still deletes nothing.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `archive-page`: the four steps, folders archived before, live progress with the time left, showing the folder.

## Impact

- `core/archive_job.py` and `core/pacing.py` (bytes sent, time left), `core/catalog.py` (`recent_batches`), new `core/reveal.py`, `web/archive.py`, templates, style sheet, tests, README, NOTICE, CHANGELOG.
- New vendored file: htmx 2.0.11 (0BSD), loaded on the page of a run under way only, and set to run no script from an answer. No new Python dependency, no AWS call and no price change.
