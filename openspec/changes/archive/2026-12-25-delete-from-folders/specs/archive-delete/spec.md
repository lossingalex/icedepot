# archive-delete Specification (delta)

## ADDED Requirements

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

## MODIFIED Requirements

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
