# Proposal

## Why

In Folders, several files can be ticked and then restored, moved or deleted together. Folders cannot: each one has to be opened, or dragged, on its own.

## What Changes

- Each folder in the content of Folders gets a tick box, in Thumbnails and in Tree, also on the first page with the folders at the top. Folders and files can be ticked together, and Shift with a click ticks a row of them.
- The bar says what is ticked, such as "2 folders and 3 files, 1.2 GB", and its buttons work on all of it: **Add to restore basket**, **Move to…**, **Delete…**, **Clear**.
- Dragging a ticked folder or file moves everything that is ticked.
- One delete page covers all that is ticked, with one confirmation. Folders with no file in them are named. When nothing but empty folders is ticked, the page removes them, which can be undone.
- When a basket is full, the page says how many files did not fit. Before, they were left out without a word, and several folders fill a basket of 1,000 files quickly.
- Adding the same folders, month or search again after the request takes the files that did not fit: those being restored or ready are left out and counted. Before, the same first 1,000 files came again.
- A folder whose name starts or ends with a space can be added to the basket. Before, nothing was added.

## Not in this change

- Tick boxes in the tree on the left: it is there to find the way, and its folders can be on many levels.
- Keeping what is ticked while going to another folder.

## Impact

- `core/moves.py`, `core/place_delete.py`, `core/restore.py`, `web/move.py`, `web/delete_places.py`, `web/restore.py`, templates and scripts of the folder pages. The rules of a move and of a delete stay as they are: both took several folders already.
- No new record in the bucket, no new catalog version, no new dependency.
