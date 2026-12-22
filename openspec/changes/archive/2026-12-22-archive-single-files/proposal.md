# Proposal

## Why

IceDepot archives only whole folders. To archive one video, a person must move it to a folder of its own or archive everything beside it.

## What Changes

- `icedepot archive FILE...` archives one or more files of the same folder. A folder still works as before.
- On the archive page, the folder browser lists the files with a box to tick, the path field takes the path of a file, and macOS and Windows get a button for the system's file dialog.
- A file keeps the place it has in its folder: the collection is the folder's name and the key is the same as when the whole folder is archived. Archiving the folder later finds the file already archived.
- The report and the note list only the chosen files and never call the folder safe, since its other files were not checked.

## Capabilities

### Modified Capabilities

- `folder-scan`: a scan of chosen files.
- `safe-to-delete`: no safe folder after a scan of chosen files.
- `command-line`: files on `icedepot archive`.
- `archive-page`: files in the folder browser, the form and a system dialog.

## Impact

- `core/scanner.py`, `core/report.py`, `core/archive_job.py`, `cli/main.py`, `web/archive.py` and its templates, README.
- No new dependency. Local files are still only read. Chunked mode stays for folders only.
