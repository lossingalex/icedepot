# archive-delete Specification

## Purpose

Delete archived files from the archive for good, with their thumbnails, previews and catalog records, through the MFA-guarded admin role and only after the person confirms, so a rebuild or another computer does not bring them back as missing.

## Requirements

### Requirement: Delete plan
Before deleting, IceDepot SHALL show, from the catalog alone, each file to delete (its path and key), how long it has been stored, its other recorded paths, the thumbnails and previews that go with it, the total size and the early-deletion charge. A key that is not a file of the signed-in bucket in the catalog, or a file still being uploaded, SHALL be refused before anything is written.

#### Scenario: Plan of one file
- **WHEN** the person asks to delete `data/photos/a.jpg`, which has a copy recorded at `photos/copy/a.jpg`
- **THEN** the plan lists the file, its other path and its thumbnails, and nothing is written to the bucket or the catalog

#### Scenario: Unknown key
- **WHEN** the person asks to delete a key the catalog does not hold for the bucket
- **THEN** IceDepot says so and deletes nothing

### Requirement: Early-deletion charge
The charge SHALL be the storage, at the bundled Deep Archive price of the bucket's region, of the days left of the 180-day minimum for each file still in the bucket, counting the per-object overhead. The days SHALL be counted from the file's upload time, else its run's start; with neither, the whole minimum SHALL be counted. In a region without bundled prices, IceDepot SHALL say it cannot estimate the charge.

#### Scenario: File stored 30 days
- **WHEN** a file uploaded 30 days ago is planned for deletion in `us-east-1`
- **THEN** the charge is the storage of that file for 150 days

#### Scenario: File stored more than 180 days
- **WHEN** every file planned has been stored at least 180 days
- **THEN** IceDepot says there is no early-deletion charge

### Requirement: Confirm before deleting
IceDepot SHALL delete nothing, and write nothing, unless the person confirmed after seeing the plan by typing the word `delete`. There SHALL be no option that skips the question.

#### Scenario: Other answer
- **WHEN** the person answers anything other than `delete`
- **THEN** nothing is written to the bucket or the catalog

### Requirement: Admin role only
The deletes SHALL be made with the `IceDepotAdmin` role. IceDepot SHALL check that it can assume the role before asking for confirmation, and when AWS refuses it SHALL say how recent a sign-in with MFA is needed, as the person chose (specs/delete-sign-in). The everyday role SHALL remain unable to delete anything under `data/` or `_thumbs/`.

#### Scenario: No recent MFA
- **WHEN** AWS refuses the switch to `IceDepotAdmin`
- **THEN** IceDepot explains how recent a sign-in with MFA is needed for deleting, does not ask for confirmation, and deletes nothing

### Requirement: Deletion record first
Before deleting a group of files, IceDepot SHALL write `_deletions/<UTC timestamp>-<6 hex>.json` with `If-None-Match: *`, naming the key, size and SHA-256 of each file of the group, the time and the computer. When the record cannot be written, no file of the group SHALL be deleted. A record that S3 holds although its answer was lost SHALL count as written.

#### Scenario: Record refused
- **WHEN** S3 refuses the deletion record
- **THEN** IceDepot says so and deletes nothing

#### Scenario: Stopped after the first group
- **WHEN** the person stops the delete of a folder after its first group
- **THEN** no deletion record names the files that stay

### Requirement: Everything about the file goes
For each file that leaves the archive, IceDepot SHALL mark it missing in the catalog, remove every version and delete marker of its exact key under `data/`, then its catalog records (object, other paths, photo details, thumbnails, search entry), then the versions of its thumbnails and previews that no other file of the bucket with the same SHA-256 still uses. Other keys, and local files, SHALL NOT be touched.

#### Scenario: Deleted file
- **WHEN** a confirmed delete of `data/photos/a.jpg` finishes
- **THEN** the bucket holds no version of it or of its thumbnails, the catalog and search no longer find it, and the other files are unchanged

#### Scenario: Shared content
- **WHEN** another archived file has the same SHA-256
- **THEN** the thumbnails stay and the plan says so

#### Scenario: Thumbnail record naming another file
- **WHEN** the catalog lists `data/photos/b.jpg` as a thumbnail of `data/photos/a.jpg`, and the person deletes `a.jpg`
- **THEN** `b.jpg` keeps every version, and the plan names `data/photos/b.jpg` as a recorded key that is not deleted

#### Scenario: Stopped after the original is gone
- **WHEN** the run stops (an error or Ctrl+C) after every version of `data/photos/a.jpg` was removed and before its catalog records are
- **THEN** the catalog records `a.jpg` as missing, not verified, the report does not call its local copy safe to delete, and the next archive run uploads it again

### Requirement: Stop at the first failure
When S3 refuses to delete a file's original or a version of it is left behind, IceDepot SHALL stop after the group of files it is in, keep the file's catalog record and list it and the files not deleted. The record SHALL get its earlier status back when the bucket still holds the original with the catalog's SHA-256 and size, and SHALL stay missing otherwise, and IceDepot SHALL say that the file may be partly deleted. The first group SHALL be one file.

#### Scenario: Refused delete
- **WHEN** S3 refuses to delete the versions of the first of two files
- **THEN** neither file's catalog record is removed, the first is still recorded as verified, and both are listed as not deleted

#### Scenario: Refused in a group
- **WHEN** S3 refuses one file in the middle of a group
- **THEN** the other files of the group are deleted, that file is still recorded as verified, and no further group is started

#### Scenario: Partly deleted
- **WHEN** S3 removed the current version of a file and then refused to remove an older one
- **THEN** its catalog record stays and is marked missing, and IceDepot says the file may be partly deleted

### Requirement: Lock and snapshot
A delete SHALL hold the archive lock in `icedepot.json` while it runs, save a catalog snapshot afterwards when the catalog changed (a file deleted, or a record left missing), also when the run stopped on an error part way, and release the lock. When another computer holds the lock, nothing SHALL be deleted, and the page SHALL link to the unlock page for a lock left behind.

#### Scenario: Lock held elsewhere
- **WHEN** another computer holds the archive lock
- **THEN** IceDepot says so and deletes nothing, and the page links to the unlock page

#### Scenario: Stopped part way
- **WHEN** the original of a file was removed and the run then stopped on an error
- **THEN** a catalog snapshot is saved before the lock is released

### Requirement: Thumbnail keys come from the content
The thumbnails and previews deleted with a file SHALL be only the standard keys `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>` of the file's SHA-256, for the variants `s256`, `poster`, `p512`, `p1024`, `p1600`, `clip480-5s` and `clip480` recorded for it. A recorded key that is not the standard one for its file and variant, or an unknown variant, SHALL NOT be deleted, and the plan SHALL name it.

#### Scenario: Planted key in a downloaded snapshot
- **WHEN** a snapshot made on another computer records `data/photos/b.jpg` as the `s256` of `a.jpg`, this computer syncs, and the person deletes `a.jpg`
- **THEN** the sync drops that record, and `b.jpg` keeps every version

#### Scenario: Unknown variant
- **WHEN** the catalog records a thumbnail of `a.jpg` under a variant IceDepot does not make
- **THEN** the plan names its key and the delete leaves it

#### Scenario: Previews of every size
- **WHEN** the person deletes a photo with `s256`, `p1600` and `p512` recorded
- **THEN** all three are deleted

### Requirement: Checks before deleting
Before writing the deletion record, IceDepot SHALL check every planned file: its key SHALL be under `data/`, each thumbnail or preview key under the file's own `_thumbs/<first two characters>/<SHA-256>/`, and an object at its key SHALL have the catalog's SHA-256 (`icedepot-sha256`) and size. When a check fails, or the object cannot be checked, IceDepot SHALL say which file and why, and write and delete nothing.

#### Scenario: Object with other content
- **WHEN** the object at `data/photos/a.jpg` has another SHA-256 or size than the catalog records
- **THEN** IceDepot says the catalog does not match the bucket, and nothing is written or deleted

#### Scenario: File missing from the bucket
- **WHEN** the catalog records the file as missing and the bucket has no current object at its key
- **THEN** the checks pass, and the delete removes any version left and the catalog records

### Requirement: Leftover thumbnails do not stop the run
When a thumbnail or preview of a deleted file cannot be removed, IceDepot SHALL go on with the next file, count the file as deleted and list each leftover key with the reason, so the person can remove it later. The original and its catalog records SHALL already be gone at that point.

#### Scenario: Thumbnail refused
- **WHEN** S3 refuses to delete the `s256` thumbnail of `data/photos/a.jpg`
- **THEN** `a.jpg` is listed as deleted, its catalog records are gone, the thumbnail key is listed as left in the bucket, and the next file is deleted

### Requirement: Catalog failure after the original is gone
When the catalog records of a file cannot be removed after every version of its original was removed, IceDepot SHALL count the file as deleted, say that its original was removed and that its records stay marked missing, and stop.

#### Scenario: Catalog refuses
- **WHEN** the catalog cannot remove the records of `a.jpg` after its original is gone
- **THEN** the message says `a.jpg` was deleted from the bucket, the catalog records it as missing, not verified, and the run stops

### Requirement: The catalog changed since the plan
Inside the lock and before anything is written, IceDepot SHALL look each planned file up again in the catalog by key, and SHALL use the record it finds now. When a file is no longer recorded at its key, or its record has another SHA-256 or size, IceDepot SHALL delete nothing and ask the person to make the plan again.

#### Scenario: Synced while confirming
- **WHEN** a sync replaced the bucket's catalog records, with new ids, after the plan was shown
- **THEN** the delete uses the new records, and the deleted file is no longer recorded as verified

#### Scenario: File changed since the plan
- **WHEN** the record at the planned key now has another SHA-256
- **THEN** nothing is written or deleted, and IceDepot says the catalog changed since the plan

### Requirement: The plan uses a synced catalog
Before making the plan, `icedepot delete` SHALL sync the catalog with the bucket, as `icedepot archive` does. When the sync fails or is left for later, it SHALL say so and when the catalog last matched the bucket, and go on. The delete page SHALL say when the catalog last matched the bucket, in local time and in words, and that Sync now on the health page brings in changes made on other computers.

#### Scenario: Path recorded on another computer
- **WHEN** another computer recorded a second path for the content of `data/photos/a.jpg` and saved its catalog, and the person runs `icedepot delete data/photos/a.jpg`
- **THEN** the plan lists that second path

#### Scenario: Sync fails
- **WHEN** the sync before the plan fails
- **THEN** IceDepot says the catalog was not synced and when it last matched the bucket, then shows the plan

#### Scenario: Last sync on the delete page
- **WHEN** the catalog last matched the bucket at 14:35 UTC today, the computer's zone is seven hours ahead, and the person opens the delete page
- **THEN** the page says "today, 21:35"

### Requirement: A Live Photo goes with its video
When a file to delete is the photo of a Live Photo, the plan SHALL also hold its short video, as a file of its own that names the photo, with its size, charge, thumbnails and previews, but only when the keys of the two are the same before the extension. The video SHALL be deleted after the photo. When another archived photo that is not being deleted is paired with the same video, the video SHALL stay. Deleting only the video SHALL NOT delete the photo.

#### Scenario: Live Photo deleted
- **WHEN** the person plans to delete `IMG_0001.HEIC`, archived with its 3-second `IMG_0001.MOV`
- **THEN** the plan lists both files and says the video is deleted with the Live Photo

#### Scenario: Video shared with a RAW file
- **WHEN** `IMG_0001.JPG`, `IMG_0001.DNG` and `IMG_0001.MOV` are archived and only the JPG is to be deleted
- **THEN** the plan holds the JPG alone

#### Scenario: Video cannot be deleted
- **WHEN** the photo was deleted and the bucket refuses to delete the video
- **THEN** the person is told that the photo was deleted and the video is still archived

#### Scenario: Unrelated file recorded as the video
- **WHEN** the catalog records `data/family/party.mov` at the path `photos/IMG_0001.MOV`, next to `data/photos/IMG_0001.HEIC`, and the person deletes the photo
- **THEN** the plan holds the photo alone, and `party.mov` keeps every version

### Requirement: The delete page deletes only what it showed
The forms of the delete page SHALL carry the key, SHA-256 and size of the file shown, never its catalog id alone, and a value that identifies every file of the plan shown. `POST /delete` SHALL plan again from the key and SHALL delete nothing unless the file still has that content and the plan holds exactly the files shown. Otherwise the page SHALL say that the archive changed since it was shown and that nothing was deleted.

#### Scenario: Sync while the page is open
- **WHEN** the delete page shows `a.jpg`, a sync then gives its catalog id to `b.jpg`, and the person confirms
- **THEN** `b.jpg` keeps every version, and `a.jpg` is deleted only if it is still recorded with the content shown

#### Scenario: Video the page did not show
- **WHEN** a sync brings in the video of the photo shown, and the person confirms
- **THEN** nothing is deleted, and the page now shows both files with a new form

### Requirement: The plan points out a key under another name
When the key of a file to delete is not the one its recorded path gives, apart from a number the archive added, the plan SHALL give the key and ask the person to check that it is the file they mean.

#### Scenario: Key and path differ
- **WHEN** the file recorded at `photos/IMG_0001.MOV` has the key `data/family/party.mov`
- **THEN** the plan says that the bucket holds it as `data/family/party.mov`

### Requirement: The plan names a video that stays
When a photo to delete is shown as a Live Photo and its short video is not deleted with it, because its key has another name or it is also another photo's, the plan SHALL give the video's key and say that it stays in the archive.

#### Scenario: Video stored with a number
- **WHEN** the person plans to delete `data/photos/IMG_1.jpg`, whose short video is stored as `data/photos/IMG_1 (2).mov`
- **THEN** the plan holds the photo alone and says that `data/photos/IMG_1 (2).mov` stays in the archive

### Requirement: Delete a folder or chosen files
IceDepot SHALL delete a whole folder, or chosen files, from the archive, after one confirmation for all of them. The folder SHALL be the one IceDepot shows, after moves: files moved into it are in it, files moved out of it are not. A file still being uploaded SHALL stay, and the plan SHALL say how many there are.

#### Scenario: Folder with subfolders
- **WHEN** the person deletes the folder `trips/Samui`, which holds 2 files and a subfolder with 3 files, all found nowhere else
- **THEN** the bucket holds no version of the 5 files, the catalog does not list them, and the other files of `trips` are unchanged

#### Scenario: File moved out before
- **WHEN** `trips/Samui/a.jpg` was moved to `family`, and the person deletes `trips/Samui`
- **THEN** `a.jpg` stays in the archive, shown in `family`

#### Scenario: Folder the person made
- **WHEN** the person made the folder `trip` and an empty folder in it, moved files into it, and deletes it
- **THEN** neither folder shows any more

#### Scenario: Name that starts the same
- **WHEN** the person deletes `trips/Samui` and a folder `trips/Samui 2020` exists
- **THEN** no file of `trips/Samui 2020` is deleted

### Requirement: The archived copy goes with its last place
A delete of a folder or of chosen files SHALL remove only the places that are in the folder, or where the chosen files are shown. A file that has another recorded place SHALL stay in the archive with its thumbnails and previews, and SHALL be shown at one of its other places. A file with no other place SHALL leave the archive.

#### Scenario: Found in two folders
- **WHEN** `phone/a.jpg` was also found at `family/a.jpg`, and the person deletes the folder `phone`
- **THEN** every version of the archived copy stays, and IceDepot shows the file at `family/a.jpg`

#### Scenario: Last place
- **WHEN** the person then deletes the folder `family`
- **THEN** the bucket holds no version of the file

#### Scenario: Both places in the folder
- **WHEN** a file is recorded at `phone/a.jpg` and `phone/copy/a.jpg` only, and the person deletes `phone`
- **THEN** the file leaves the archive

#### Scenario: Only the other path is in the folder
- **WHEN** a file is shown at `family/a.jpg` and also recorded at `phone/a.jpg`, and the person deletes `phone`
- **THEN** the file stays at `family/a.jpg`, and `phone/a.jpg` is no longer recorded

### Requirement: What counts as a place
The path a file was archived from SHALL NOT count as a place once the file is shown elsewhere, until a later archive run finds the file there again. The other paths of a chosen file that are in the same folder SHALL go with it. When another file has the name at the place where a file is to be shown, it SHALL get a number, as in a move.

#### Scenario: Two copies in one folder
- **WHEN** a file is recorded at `phone/a.jpg` and `phone/a copy.jpg` only, and the person ticks it and deletes it
- **THEN** the file leaves the archive

#### Scenario: Folder archived again
- **WHEN** the folder `family` was deleted while its file stayed at `phone/a.jpg`, `family` is archived again, and the person deletes `phone`
- **THEN** the file stays in the archive, shown at `family/a.jpg`

#### Scenario: Name taken
- **WHEN** a file is to be shown at `phone/x.txt`, and another file is shown there
- **THEN** it is shown as `phone/x (2).txt`

### Requirement: Places taken away stay away
Before the catalog changes, the places taken away SHALL be recorded in the bucket: a move record for a file shown at another place now, and a deletion record that names the paths taken out. A sync, a merge with another computer and a rebuild SHALL keep the result of a delete.

#### Scenario: Rebuilt from the bucket
- **WHEN** a folder was deleted whose files partly stayed at other places, and the catalog is rebuilt from the manifests
- **THEN** the files that left are not listed, and the others are shown at the same places as before the rebuild

#### Scenario: Both computers changed
- **WHEN** a second computer archived other files meanwhile, and then syncs
- **THEN** its catalog shows the result of the delete and its own files

### Requirement: Plan of a delete by place
Before anything is changed, the plan SHALL give the number and size of the files that leave the archive and the early-deletion charge for them, the number of files that stay and where each one is shown afterwards, and the names of the files. When there are too many names, it SHALL say how many are not shown. A file whose key is not the one of the place shown SHALL be named with its key, before the others.

#### Scenario: Some leave and some stay
- **WHEN** 3 files of a folder have no other place and 2 have one
- **THEN** the plan says that 3 files leave the archive for good with their size and charge, and that 2 stay, each with the place it stays at

#### Scenario: Moved here from another folder
- **WHEN** `data/family/party.jpg` was moved into the folder `junk`, and the person asks to delete `junk`
- **THEN** the plan names it first, with `data/family/party.jpg`

### Requirement: Confirming a delete by place
When at least one file leaves the archive, the delete SHALL need the word `delete` typed and the `IceDepotAdmin` role, as for one file. When every file stays, it SHALL need a confirmation, but neither the word nor the role.

#### Scenario: Word not typed
- **WHEN** the person confirms the delete of a folder without the word `delete`, and files would leave
- **THEN** nothing is written to the bucket or the catalog

#### Scenario: Every file stays
- **WHEN** every file of the folder has another place, and the person confirms
- **THEN** the folder is gone from the Folders page, and no object is deleted

### Requirement: Only what was shown
A delete by place SHALL sync the catalog first, and SHALL delete nothing when the sync fails. It SHALL make the plan again after the sync and again under the archive lock, and SHALL change nothing unless it is the plan the person saw and the bucket's catalog is the one this computer last matched. The delete of a file by its key SHALL follow the same rules, and SHALL delete nothing when the file has other places than those shown.

#### Scenario: Other place recorded on another computer
- **WHEN** another computer deleted the last other place of a file, or recorded a new one, after the plan was shown
- **THEN** nothing is deleted, and IceDepot says that the archive changed and to look at it again

#### Scenario: Sync fails
- **WHEN** the catalog cannot be synced
- **THEN** nothing is deleted and IceDepot says so

### Requirement: What other computers did counts
Under the lock it SHALL take in the archive runs whose manifest the catalog does not know, and follow the moves; when the bucket does not give them, or a newer IceDepot wrote them, it SHALL delete nothing. Before each group of files it SHALL follow the moves again, and leave out a file that is not shown any more where the person saw it.

#### Scenario: Archive run that did not save its catalog
- **WHEN** another computer found a file of the folder at `work/a.jpg`, wrote its manifest and went down
- **THEN** nothing is deleted, and the next plan says that the file stays at `work/a.jpg`

#### Scenario: Moves cannot be read
- **WHEN** S3 does not give a move record, or a newer IceDepot wrote it
- **THEN** nothing is deleted and IceDepot says so

#### Scenario: Moved out while the delete runs
- **WHEN** a file is moved to another folder after the delete started and before its group
- **THEN** the file stays in the archive, and the result says how many files were moved meanwhile

### Requirement: Many files
IceDepot SHALL delete the files in groups, the first one of a single file, with several requests at the same time. It SHALL show how many files are done, and SHALL stop after the group under way when the person asks, or when the archive lock is no longer its own. What was deleted until then SHALL be recorded, and deleting the folder again SHALL go on with the rest.

#### Scenario: Stopped by the person
- **WHEN** the person presses Stop while a folder of 1,000 files is deleted
- **THEN** no further group is started, the page says how many files were deleted and how many were not, and the folder still shows those

#### Scenario: Deleted again after a failure
- **WHEN** a file of the folder was left recorded as missing because S3 did not answer, and the person deletes the folder again
- **THEN** every version of that file is removed too

### Requirement: Files left missing by a delete come back
A sync SHALL ask the bucket for the files that the catalog records as missing, unless there are more than 200, and SHALL record those it still holds with the catalog's SHA-256 and size as archived again. A delete SHALL NOT remove a file that the bucket holds and the plan called missing: it SHALL show the plan again.

#### Scenario: Network lost during a delete
- **WHEN** the network goes away while a group of files is deleted, and the catalog is synced later
- **THEN** the files that are still in the bucket show in their folder again

### Requirement: The delete runs while the pages stay open
On the pages, a delete by place SHALL run in the background, never at the same time as an upload, a sync or an audit, and a page SHALL show its progress, a Stop button and then its result. The pages SHALL show fixed texts only, with error details in the server's log.

#### Scenario: Upload under way
- **WHEN** an upload is under way and the person confirms the delete of a folder
- **THEN** nothing is deleted, and the page says that IceDepot is busy

#### Scenario: Result
- **WHEN** the delete of a folder ends
- **THEN** the page says how many files left the archive and how many stay in other folders, and leads back to the folder above

### Requirement: A key used again after a delete
When a file was deleted and another was archived at its key later, a catalog rebuild or merge SHALL hold the records of the later one only: its content, and the other paths recorded since the delete. What came first SHALL be told by the times S3 received the objects, the manifests and the deletion records, whatever the clocks of the computers say.

#### Scenario: Edited and archived again
- **WHEN** `data/trip/a.txt` was deleted and archived again with other content, and a computer that knew the old one syncs
- **THEN** its catalog has the content that the bucket holds, and a local file with the old content is not called safe to delete

#### Scenario: Archived again by a run that did not finish
- **WHEN** the run that archived `data/trip/a.txt` again ended before it wrote its manifest, and another computer merges
- **THEN** its catalog has the content of the object in the bucket

#### Scenario: Clocks that differ
- **WHEN** a computer whose clock is 10 minutes ahead deletes the folder `phone`, and another archives `phone` again a minute later
- **THEN** every computer records the files at their place in `phone`

### Requirement: Records that come late
When a key was deleted and used again, a manifest that S3 received before the object that is there now SHALL be about the earlier file, except for a path that S3 received after the delete with the SHA-256 of the file that is there now. When the object is older than the deletion record, the delete did not get to it, and its records SHALL stay.

#### Scenario: Manifest of a run cut off
- **WHEN** a run is cut off, its file is deleted by another computer, its manifest comes after that, and the name is used again for another file
- **THEN** a rebuild holds the records of the file that is there now

#### Scenario: Delete that stopped
- **WHEN** the admin sign-in ends before S3 deletes `data/trip/a.txt`, which a deletion record names, and the manifest with its other path comes later
- **THEN** a rebuild holds the file with its other path

### Requirement: Files from Apple Photos
When files to delete came from the Apple Photos import, the plan SHALL say how many, before the delete, and that photos still in Photos have to be taken out of the album "IceDepot: archived" there. After the delete, the result SHALL say it again for the files that left the archive. This SHALL count for each way to delete, on the pages and in the terminal. IceDepot SHALL change nothing in Photos.

#### Scenario: Delete an imported folder
- **WHEN** two photos were imported from Apple Photos and the person deletes their folder from the archive
- **THEN** the page says before and after the delete that 2 files came from Apple Photos, and to take them out of the album "IceDepot: archived"

#### Scenario: Other files
- **WHEN** none of the files came from Apple Photos
- **THEN** nothing is said about Photos

### Requirement: Several folders at once
A delete SHALL take several folders and chosen files together, with one plan and one confirmation. The places in all of them count together: a file whose only places are in two of the folders SHALL leave the archive. The plan SHALL name the folders. A folder the person made that holds no file SHALL be named as empty and SHALL go with the others. When only empty folders are chosen, the page SHALL offer to remove them, without the word or the role, and that SHALL be undoable.

#### Scenario: Two folders and a file
- **WHEN** the person deletes the folders `trips` and `phone` and the file `docs/a.txt` together
- **THEN** one confirmation deletes all their files, and the other files of `docs` are unchanged

#### Scenario: Both places chosen
- **WHEN** a file is recorded at `phone/a.jpg` and `family/a.jpg` only, and the person deletes the folders `phone` and `family` together
- **THEN** the plan says that it leaves the archive

#### Scenario: An empty folder among them
- **WHEN** the person deletes a folder with 3 files and the empty folder `Family` together
- **THEN** the plan says that `Family` is empty and goes too, and afterwards neither shows

#### Scenario: Only empty folders
- **WHEN** the person ticks two empty folders and presses "Delete…"
- **THEN** the page says that no file is in them and offers to remove them, and "Undo" brings them back
