# Design

## What a place is

A file is shown at one place (`core.places`): where it was archived from, or where it was moved. The same content found again elsewhere is not stored twice: the other path is recorded next to it, as an alias. So a file has one place that is shown, and maybe others. Deleting a folder removes the places that are in it.

- No place is left: the file leaves the archive, as `icedepot delete` does it.
- A place is left: the file stays. When the place shown is gone, the file is shown at the first other place, by name.
- Only another path is in the folder, and the file is shown elsewhere: that path is taken out of the records, nothing else.

A ticked file goes from the folder it is shown in. A second copy next to it, in the same folder, goes too: the folder shows the file once, so a file that "comes back" under the other name would look like a delete that did not work.

When another file already has the name at the place where a file that stays is to be shown, the file gets a number, as after a move.

The folder is the one the person sees: files moved into it are in it, files moved out are not. Files recorded as missing go with the folder when they have no other place, so a delete that stopped half way can be finished by deleting the folder again. A file still being uploaded stays, and the page says how many.

The two parts of a Live Photo are both in the folder, so both go. The video of a ticked photo goes with it, by the rules of `icedepot delete`, when it is shown in the same folder.

## Nothing new to keep in the bucket

A place taken away must hold through a sync, a merge and a rebuild, also on a computer with an older version. Two records do that already:

- a **move record** shows the file at its other place,
- a **deletion record with paths** takes the paths in the folder out (`icedepot remove-path` writes the same).

The path the file was archived from stays recorded, as after any move: the local file there is still the one in the archive, and "safe to delete" is still true for it. It is no place any more, so it does not keep the file in the archive.

When that folder is archived again, the path is a place again, and is recorded like any other copy that was found. The same file after a plain move is not: the person sorted it elsewhere, and archives the folder on the computer every month. The two are told apart by the other paths a file has: only a file that has some can have stayed after a delete.

The other choice was to rewrite the recorded path and the key it belongs to. That needs a new kind of record and new rules in the rebuild, and older versions would bring the place back.

## The last place is really the last

A place recorded by another computer must count. So before a delete by place:

1. the catalog is synced, and the plan is made again and must be the one shown;
2. under the archive lock, the bucket's catalog must be the one this computer last matched, and the plan is made once more.

Otherwise nothing is deleted and the page shows the new plan. When the sync fails, nothing is deleted either.

Three more things can hide a place, so they are checked under the lock too (`sync.settle`):

- **An archive run whose computer went down** after its manifest and before its catalog. Each run is known by its id, so a manifest that this catalog does not know is taken in first. One that can never be read records nothing, and does not block deletes for good.
- **Move records that S3 does not give now**, or that a newer IceDepot wrote. A sync only warns about those, but a delete stops.
- **A move made while the delete runs.** A move takes no lock. Each group therefore marks its files missing first, which makes this computer refuse to move them, and then reads the move records again. A file that is not shown any more where the person saw it stays. What is left is a move that another computer makes in the second or so in which a group of files goes.

The delete of one file by its key, on the pages and with `icedepot delete KEY`, follows the same rules: it goes with every place, so it must be the places the person saw.

## Order

Files that leave go first, then the places of the others. Each half is complete on its own, so a run that stops leaves nothing half recorded: the folder still shows what is left, and deleting it again goes on.

Last, when everything went well, the folder and the folders in it are forgotten when the person had made them by hand (`moves.forget_folder`), so that no empty folder stays behind.

The same times decide whether a place taken out was found again by a later archive run. The clocks of two computers can be minutes apart, and the time in a run's id against the time in a record would then forget a place that is there. The computers' own times count only within one second of S3's.

The audit reads the deletion records in the same way. Otherwise each file of a folder that was deleted and archived again would be a problem that nobody can clear.

## Many files

One file takes about ten requests, so 27,000 files one after the other would take hours, longer than the hour the admin sign-in lasts. Files are deleted in groups of 100, with 10 requests at the same time. The first group is one file: when S3 refuses it, nothing else is tried. For each group:

1. the files are marked missing in the catalog, in one step;
2. those that were moved elsewhere meanwhile are left out, and a deletion record names the others;
3. every version of each original is removed, and S3 is asked again whether one is left;
4. the records of those that are gone are removed, in one step;
5. their thumbnails and previews are removed: one list and one delete for each file.

A file that S3 refuses gets its status back, as before, and the run stops after that group. Ctrl+C or Stop ends the run after the group under way. A file that may be gone is never recorded as archived.

One deletion record for each group, not one for the run: after a Stop, a record of the whole run would name files that stayed, and a rebuild would call one of those deleted if it were lost later.

When the network goes away in a group, up to 100 files may be left recorded as missing though they are still there. When S3 could not even list a file's versions, nothing of it was deleted, and it gets its status back at once. For the others, the next sync asks S3 again (`HeadObject`), under the lock so that no delete is at work, and shows those that are there. A catalog with more than 200 missing files is left to the audit. A delete that meets such a file changes nothing and shows the plan again, because the plan called it gone.

## Archived again after a delete

A key that was deleted can be used again. The manifests of both files stay in the bucket, so a rebuild or a merge must not mix them: the records must be those of the file that is there now, or the catalog would call a local file safe to delete whose content is gone. A deletion record says when the first one went. When a later manifest uploaded the key again, what older manifests say of it is left out, other paths included. Times are the ones S3 gave the manifests and records, whatever the clocks of the computers say. The object itself counts too: a run can end after its upload and before its manifest, and then only the object is newer than the delete. Its own details are then what is recorded, and a merge stops when S3 does not give them. Without a deletion record, a key with two contents is asked for in S3, and the content it holds counts.

The thumbnails of a file are removed with one request instead of three for each. S3's answer names each one it refused; it is not asked again afterwards. For the originals it still is.

## The page

The plan of a folder can hold tens of thousands of names. The page shows the numbers and the first 10 names of each group, and up to 500 more when opened. A file whose place is not the one it was archived from says so, and those come first: a wrong or planted move record must not make somebody delete a family photo with a folder called "junk" without seeing it.

The delete itself runs as the server's one run, like the audit, so it never overlaps an upload, and the page that follows it asks for the progress every two seconds. The sign-in and the admin role are checked before it starts, so those problems show on the plan, where they can be fixed.

A single file with one place keeps its page and its sheet in the viewer. When it has places in other folders, that page offers to delete it from this folder only, which leads to the plan above, or with every place, as before.
