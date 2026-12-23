# Proposal

## Why

An archive is organized the way the folders were on the computer on the day they were archived. Later you may want it another way: the trip photos of three computers in one folder, or one photo in the folder of its year. Today that is not possible: a file stays where it was archived.

A file in Deep Archive cannot be renamed. A real move means restoring the file, copying it under the new name and deleting the old one: hours of waiting, a charge, and work on what may be the only copy. For a tidier archive that is too much.

## What Changes

- Files and folders can be moved in IceDepot, into any folder of the archive or a new one. A move is **sorting only**: it changes where IceDepot shows a file. The file in Deep Archive keeps its name and place, and nothing on the computer changes.
- In the Folders page: drag a file, the ticked files or a folder onto another folder, in either display. Without dragging: **Move to…** for ticked files and in the viewer, and **Move this folder** on the page of a folder, both with a page to choose the folder.
- **Undo** after a move, and **Put back where archived from** for files moved before.
- The new place counts everywhere files are looked for: folders, library, search, restore basket, downloads and share links. A restore saves the files in the folders shown.
- The path a file was archived from stays recorded. "Already archived" and "safe to delete" look at that path, so a move never makes a file look missing or new.
- Each move writes a small record under `_moves/` in the bucket, so the sorting comes back with a rebuilt catalog and reaches the other computers, also when both changed.
- The Folders page explains all this in plain words: the files in Deep Archive are not touched, and the sorting is there to make organizing and restoring easier.
- `icedepot move <files and folders> --to <folder>`, and `--back`.

## Not in this change

- Renaming a file or a folder. A name changes only when it is taken in the new folder: it gets a number.
- A real move in the bucket. It can be added later on top: the sorting stays.
- Rules for files archived later. New files of a folder that was moved show at the path they were archived from, and can be moved too. The page says so.

## Impact

- Catalog version 6: `objects` gets the place shown, and a new table keeps the names of the move records followed. An older IceDepot cannot download a catalog of version 6. It can still archive, and then saves a merge made from its own catalog, without any move. So every sync compares the names with the bucket's records and follows them again when one is missing. Every computer should be updated all the same, to show the moves.
- New: `core/places.py`, `core/moves.py`, `cli/move.py`, `web/move.py`, `move.js`. Changed: browsing, search, totals, restore basket, share, rebuild and sync read the place shown. `README.txt` in the bucket names `_moves/` (text version 2).
- Costs one PUT for each move, one LIST per sync, and one GET per record in a rebuild, a merge or when records are followed again. The setup stack does not change: the everyday role may already write there.
- No new dependency.
