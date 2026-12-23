# Proposal

## Why

Files can be sorted into other folders in IceDepot, but a folder only exists while a file is in it. To prepare a new order, you want to make the folders first and then fill them. Today that is not possible, and a new folder can only be made while moving something into it.

## What Changes

- **New folder** on the Folders page, in both displays and in every folder: write a name, and the empty folder is there. `Family/2026` makes both folders.
- An empty folder is a folder like the others: it shows as "Empty" in both displays and in the tree, takes files and folders by dragging or with "Move to…", and can be moved with "Move this folder".
- A folder you made stays when its last file leaves it. **Remove this folder** on the page of an empty folder takes it away. **Undo** works for both.
- Like a move, this is **sorting only**: nothing is made in Deep Archive or on the computer. It is recorded under `_moves/` in the bucket, so the folders come back with a rebuilt catalog and reach the other computers.
- `icedepot new-folder <folder>` and `icedepot remove-folder <folder>`.

## Not in this change

- Deleting a folder that holds files. It is a change of its own, which removes archived files; it uses `moves.forget_folder` of this change to drop the folders the user made there.
- Empty folders found on the computer while archiving: they are still not archived.
- Renaming a folder.

## Impact

- Catalog version 7: a table with the folders the user made. An older IceDepot cannot read a catalog of version 7, as with version 6: every computer should be updated. Nothing is lost when one is not (see `design.md`).
- Changed: `core/moves.py`, `core/browse.py`, `core/catalog.py`, `core/places.py`, `web/move.py`, `cli/move.py`, the templates of the Folders page and `move.js`.
- Costs one PUT for each folder made or removed. The setup stack does not change.
- No new dependency.
