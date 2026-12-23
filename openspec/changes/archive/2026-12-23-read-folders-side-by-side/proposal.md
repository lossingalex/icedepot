# Proposal

## Why

The folders of the list were read one after the other. A folder with tens of thousands of files held up every folder added after it, although reading changes nothing in the archive. Only the uploads need to take turns.

## What Changes

- Up to 4 folders are read side by side, each in its own thread. More than that wait for their turn.
- Online-only files are still downloaded about 8 at a time in all (a few more for a short while when a folder starts): the folders that download share this number, because a cloud service refuses too many downloads at once.
- The folders at work share the free disk space, and only one at a time asks for it, so two that start together never count the same space twice, and one of them gets it.
- The catalog sync that comes with a review waits for the one of another review.
- Uploads do not change: one after the other, each only after its button was pressed.

## Not in this change

- A setting for the number of folders.
- Files that are already on this computer are read one at a time in each folder, so up to 4 at once in all. On a hard disk with moving parts that can take longer in total than one folder after the other. So can many tiny files (under a few hundred KB) on a fast disk: Python works on them one at a time, and the folders share it. A small folder is still ready long before a big one.

## Impact

- `web/runner.py`, `core/archive_job.py`, `core/scanner.py`, one text of the list and of the run page. No new dependency, no new AWS call.
