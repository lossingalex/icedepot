# Proposal

## Why

Deleting from the archive works for one file at a time, and the button is hidden under "More" on the page of a file. There is no way to delete a folder, or several files at once. And a file that was found in several places goes from all of them at once, although the person only wanted it gone from one folder.

## What Changes

- The Folders page gets **Delete this folder**, next to "Move this folder". Ticked files, in the folders and in the library, get **Delete…**, next to "Move to…". **Delete…** is also next to the other buttons of a file, no longer under "More".
- One page shows what a delete does before anything happens: how many files, their size, the early-deletion charge, which files **leave the archive** and which **stay in another folder**. One confirmation covers the whole folder.
- A file found in several places is only taken out of the folder that is deleted. It stays in the archive and shows in another of its places. Its archived copy goes only when its last place is deleted.
- Files leave the archive as today: the IceDepotAdmin role with MFA, the word `delete` typed, a deletion record first. When no file leaves, neither the word nor the admin role is needed.
- A delete runs in the background with its progress and a Stop button, several files at the same time, so a folder of thousands of files takes minutes and not hours.
- `icedepot delete --place <folder or file>` does the same in a terminal. `icedepot delete KEY...` stays as it is: the file goes with every place.

## Not in this change

- A bin, or an undo. A deleted file cannot come back: every version goes.
- Showing the other places of a file as files of their folder. They are listed on the page of the file, as today.

## Impact

- New: `core/place_delete.py`, `web/delete_places.py`, two templates. Changed: `core/archive_delete.py` (groups of files, thumbnails of a file removed in one request), `web/delete.py`, `cli/delete.py`, the selection bar, the header of a folder, the buttons of a file.
- Safety rule 3 holds: only the admin delete removes objects under `data/`, after the person confirmed.
- No new catalog version, no new kind of record in the bucket, no change to the setup stack, no new dependency.
- Requests to S3 cost about $0.02 for each 1,000 files deleted. Delete requests are free.
