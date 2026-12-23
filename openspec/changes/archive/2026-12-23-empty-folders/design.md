# Design

## Only the folders the user made are recorded

Every other folder is still there because of the files shown in it. Recording all folders would mean keeping two truths in step. So the catalog has one small table, `folders`, with the folders made by hand, and a page shows the folders of the files and these together.

A folder made by hand stays when its last file leaves. A folder that was only there because of its files goes with them, as before.

## Why not an object for each folder

S3 has no folders. Consoles make an empty object with a name that ends in `/`. Under `data/` that would be a write next to the originals, for something that is only sorting, and removing it would need the admin role. The move records already reach every computer and survive a rebuild, so the folders use them.

## The record

A folder is a line in a record under `_moves/`: `{"folder": "made", "collection": …, "rel_path": …}`, or `"gone"`. An empty `rel_path` is a folder at the top. Moving a folder with made folders in it writes both, next to the lines of the files, in one record: it moves as one step or not at all.

The last record that names a folder wins, in the order S3 received the records.

## Record version 2

A record with such a line has version 2; a record without one keeps version 1. An IceDepot from before this change reports a record of version 2 as "made by a newer IceDepot" and does not follow it. Without the new version it would take the folder's line for a broken file line and drop the record for good. As it is, moves of files alone still reach a computer that was not updated.

Such a computer saves a catalog that does not know these records. The next sync of an updated one finds them missing and follows all of them again, as for moves.

## Removing needs no admin role

"Remove this folder" is only for a folder with no file at any depth, and the check is made again when it runs. It drops lines of sorting, never an object. A folder that holds files gives "There are files in that folder".

## Forgetting after a delete

`moves.forget_folder` drops the made folders at and below a place. It is for deleting a whole folder from the archive: without it, the folder would stay on the page with nothing in it.

## Two changes at the same time

A record goes to S3 before the catalog changes, and that takes a moment. Meanwhile a terminal can make another folder, or a sync can bring one. So the catalog is only told which folders to add and which to take out, never the whole list read before. Only following all the records replaces the list, and that is done again when the catalog followed another record meanwhile, as for moves.
