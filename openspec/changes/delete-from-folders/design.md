# Design

## What a place is

A file is shown at one place (`core.places`): where it was archived from, or where it was moved. The same content found again elsewhere is not stored twice: the other path is recorded next to it, as an alias. So a file has one place that is shown, and maybe others. Deleting a folder removes the places that are in it.

- No place is left: the file leaves the archive, as `icedepot delete` does it.
- A place is left: the file stays. When the place shown is gone, the file is shown at the first other place, by name.
- Only another path is in the folder, and the file is shown elsewhere: that path is taken out of the records, nothing else.

The folder is the one the person sees: files moved into it are in it, files moved out are not. Files recorded as missing go with the folder when they have no other place, so a delete that stopped half way can be finished by deleting the folder again. A file still being uploaded stays, and the page says how many.

The two parts of a Live Photo are both in the folder, so both go. The video of a ticked photo goes with it, by the rules of `icedepot delete`, when it is shown in the same folder.

## Nothing new to keep in the bucket

A place taken away must hold through a sync, a merge and a rebuild, also on a computer with an older version. Two records do that already:

- a **move record** shows the file at its other place,
- a **deletion record with paths** takes the paths in the folder out (`icedepot remove-path` writes the same).

The path the file was archived from stays recorded, as after any move: the local file there is still the one in the archive, and "safe to delete" is still true for it. It is no place any more, so it does not keep the file in the archive.

The other choice was to rewrite the recorded path and the key it belongs to. That needs a new kind of record and new rules in the rebuild, and older versions would bring the place back.

## The last place is really the last

A place recorded by another computer must count. So before a delete by place:

1. the catalog is synced, and the plan is made again and must be the one shown;
2. under the archive lock, the bucket's catalog must be the one this computer last matched, and the plan is made once more.

Otherwise nothing is deleted and the page shows the new plan. When the sync fails, nothing is deleted either.

## Order

Files that leave go first, then the places of the others. Each half is complete on its own, so a run that stops leaves nothing half recorded: the folder still shows what is left, and deleting it again goes on.

## Many files

One file takes about ten requests, so 27,000 files one after the other would take hours, longer than the hour the admin sign-in lasts. Files are deleted in groups of 100, with 10 requests at the same time. The first group is one file: when S3 refuses it, nothing else is tried. For each group:

1. the files are marked missing in the catalog, in one step;
2. every version of each original is removed, and S3 is asked again whether one is left;
3. the records of those that are gone are removed, in one step;
4. their thumbnails and previews are removed: one list and one delete for each file.

A file that S3 refuses gets its status back, as before, and the run stops after that group. Ctrl+C or Stop ends the run after the group under way. A file that may be gone is never recorded as archived.

The thumbnails of a file are removed with one request instead of three for each. S3's answer names each one it refused; it is not asked again afterwards. For the originals it still is.

## The page

The plan of a folder can hold tens of thousands of names. The page shows the numbers and the first 10 names of each group, and up to 500 more when opened. A file whose place is not the one it was archived from says so, and those come first: a wrong or planted move record must not make somebody delete a family photo with a folder called "junk" without seeing it.

The delete itself runs as the server's one run, like the audit, so it never overlaps an upload, and the page that follows it asks for the progress every two seconds. The sign-in and the admin role are checked before it starts, so those problems show on the plan, where they can be fixed.

A single file with one place keeps its page and its sheet in the viewer. When it has other places, that page offers to delete it from this folder only, which leads to the plan above, or with every place, as before.
