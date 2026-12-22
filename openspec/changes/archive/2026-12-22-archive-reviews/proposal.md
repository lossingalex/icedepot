# Proposal

## Why

The archive page took one folder at a time: the next one could only be chosen when the review and the upload of the first had ended, and a review was lost when IceDepot stopped. With many folders, or online-only files that are slow to download, that means waiting in front of the page.

## What Changes

- Folders are added to a list on the archive page, one at a time, whenever wanted, also while others are read or uploaded. Each is reviewed in the background, one after the other.
- The list shows each folder's review, with **Archive for $...** and **Remove**. Folders that were agreed to are uploaded one after the other, so the lock and the catalog keep one writer.
- The list is saved on this computer. After a restart, finished reviews are there again, and one that was cut short goes on without reading again the files it had read.
- Just before an upload the folder is looked at again. When it is not what the person agreed to, nothing is uploaded and the review waits for a new answer.
- **Remove** only takes a folder off the list. No local file and nothing in the archive is touched.
- When an upload is stopped or fails, the ones after it wait until the person goes on.

## Not in this change

- No command: `icedepot archive` asks its question right away in the terminal, so it has no list.
- What the person agreed to upload is not saved: after a restart they are asked again. Files already uploaded are skipped.
- Folders are read one at a time. The files of one folder are already read side by side.

## Capabilities

### New Capabilities

- `archive-reviews`: the list, its queue, what is saved, and the check before an upload.

### Modified Capabilities

- `archive-page`: the page shows the list, and no longer allows only one folder at a time.
- `home-page`: the folders that wait for an answer.
- `command-line`: Ctrl+C while a folder is only being read.

## Impact

- New `core/reviews.py` (`reviews.sqlite` in the app data folder, never sent to the bucket), `web/runner.py` (moved out of `web/archive.py`) and `web/review_list.py`; `core/archive_job.py`, `core/scanner.py`. No new dependency, no new AWS call or permission.
