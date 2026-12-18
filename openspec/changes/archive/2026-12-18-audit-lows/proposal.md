## Why

A full code audit of `main` at 825e4dd listed nine low findings. None loses an archived file, but each one either tells the user something wrong, touches a local file it should not, or shows text it should not:

- The safe-to-delete note still says restoring from IceDepot is planned, though the restore commands and page now exist.
- A resumed download appends to whatever file is at the recorded path, even if the partial file was deleted and another file was put there.
- A video whose header date is past the year 9999 gets no media record and no poster.
- Any S3 error during a status check (an expired sign-in, throttling) marks every file of a basket as failed.
- A basket file written by a request that stopped before marking the basket requested can describe an older basket.
- File names and keys from the catalog go to the terminal as they are, control characters included.
- A cached preview copied part way is served from then on.
- A token with characters outside ASCII gives a 500 instead of a 403; removing from or clearing the basket gives a 500 on a restore file error; the folder, timeline, gallery and search pages show the catalog error's own text.
- `docs/aws-access.md` does not say what a stolen sign-in can still change (the catalog pointer and the thumbnails).

## What Changes

- Note: "How to get files back" names `icedepot restore add`, `request`, `status` and `download`, the restore page, and `icedepot sync` on another computer.
- Downloads: a new download records which file it writes (device and file number). A download is resumed only in that same file; otherwise it starts again under a free name. Downloads recorded before this change are not resumed.
- Videos: an `mvhd` date that does not fit a date is treated as unknown; the duration and size are still read.
- Restore status: only "not found" marks a file failed. Any other S3 refusal keeps what was recorded, with a "Not checked" note, as when S3 is not reached.
- Restore request: when the open basket's file is already in the bucket (left by a request that stopped), the basket gets a new id and its file is written under that id.
- Terminal: file names, keys and paths from the catalog or the restore file are shown with control characters as escapes (`core.report.printable`, used for the note already).
- Preview cache: a cached copy is used only when it has the size the catalog records. Otherwise a new copy is fetched next to it (`<variant>.1.<ext>`, up to 3 copies); the bad copy is left where it is. A downloaded object of another size than recorded is refused.
- Web: tokens are compared as bytes; remove and clear answer 503 with fixed words on a restore file or catalog error; the folder, timeline and gallery pages and the search endpoint show fixed words for a catalog error and log the error.
- Docs: a paragraph in `docs/aws-access.md` on what a stolen sign-in can still change and how to recover (`icedepot rebuild-catalog --from-manifests`).

No safety rule changes: no local file is deleted, moved or replaced (the cache keeps a bad copy and writes beside it), and nothing under `data/` is written.

## Capabilities

### New Capabilities

### Modified Capabilities
- `safe-to-delete`: the note's restore steps.
- `restore-downloads`: resume only in the file the download wrote.
- `restore-requests`: status keeps the record on S3 refusals; a stale basket file gives a new id.
- `thumbnails`: out-of-range video header dates.
- `preview-viewing`: cached copies are checked against the recorded size.
- `command-line`: names shown with control characters as escapes.
- `local-web-server`: tokens with other characters, fixed words for remove, clear and catalog errors.

## Impact

`core/report.py`, `core/download.py`, `core/restore.py` (restore file version 3: a `file_id` column in `downloads`), `core/bmff.py`, `core/previews.py`, `cli/main.py`, `cli/restore.py`, `web/security.py`, `web/restore.py`, `web/browse.py`, `web/gallery.py`, `web/app.py`, `docs/aws-access.md`, tests. No new dependency. Other open audit findings (setup template MFA rules, two computers saving catalog snapshots) are handled in their own changes.
