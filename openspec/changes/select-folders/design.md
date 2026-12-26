# Design

## The form

A folder's tick box sends `folder`, the place as the person sees it, such as `trips/Samui`. The page of a move, the page of a delete and the restore basket read `folder` and `file` from the same form. A file is still named by its key, SHA-256 and size. A folder is what is in it when the button is pressed, as with "Move this folder". A delete shows its plan first and refuses when the plan changed.

The bar stands on every folder page that lists something. It was part of the grid of files, so a page with folders only had none.

## Empty folders in a delete

The plan of a delete refuses when there is no file to delete. With several folders ticked, an empty one can be among others:

- with files elsewhere in the choice, the empty folder goes with the delete, as an empty folder inside a deleted one already does. The plan names it.
- with nothing but empty folders, no file is concerned, so neither the lock, the admin role nor the word `delete` is needed. The page then offers "Remove", the same step as "Remove this folder", and it can be undone.

## After a delete of several things

There is no single page that shows the plan of several folders again, so "Delete the rest" is only offered for one folder. For several, the page leads back to where they were ticked, and what is left is still there.

## The rest of a full basket

A basket holds 1,000 files. The files of a folder come in the same order each time, so without more the next basket would hold the same first ones. Files that are being restored or ready are therefore left out when they come from a folder, a month or a search, read from the local restore records only. A file ticked by itself is added: the person wants that one, perhaps to keep its copy longer.

A request that nobody looked at since keeps its files as "being restored". Once the longest waiting time, the days asked for and one day more are over, the copies have ended, and the files count as archived only.

## Speed

With 300 folders ticked in an archive of 100,000 files, a plan took 5 to 10 seconds. The files of a folder are now found with the index of the catalog and not by comparing the start of every path, and the names in the target of a move are looked up once and not once for each folder.
