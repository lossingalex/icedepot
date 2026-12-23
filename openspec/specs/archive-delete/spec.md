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
The deletes SHALL be made with the `IceDepotAdmin` role. IceDepot SHALL check that it can assume the role before asking for confirmation, and when AWS refuses it SHALL say that a sign-in with MFA in the last 12 hours is needed. The everyday role SHALL remain unable to delete anything under `data/` or `_thumbs/`.

#### Scenario: No recent MFA
- **WHEN** AWS refuses the switch to `IceDepotAdmin`
- **THEN** IceDepot explains that deleting needs a sign-in with MFA in the last 12 hours, does not ask for confirmation, and deletes nothing

### Requirement: Deletion record first
Before deleting anything, IceDepot SHALL write `_deletions/<UTC timestamp>-<6 hex>.json` with `If-None-Match: *`, naming the key, size and SHA-256 of each file, the time and the computer. When the record cannot be written, nothing SHALL be deleted.

#### Scenario: Record refused
- **WHEN** S3 refuses the deletion record
- **THEN** IceDepot says so and deletes nothing

### Requirement: Everything about the file goes
For each file in order, IceDepot SHALL mark it missing in the catalog, remove every version and delete marker of its exact key under `data/`, then its catalog records (object, other paths, photo details, thumbnails, search entry), then the versions of its thumbnails and previews that no other file of the bucket with the same SHA-256 still uses. Other keys, and local files, SHALL NOT be touched.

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
When S3 refuses to delete a file's original or a version of it is left behind, IceDepot SHALL stop at that file, keep its catalog record and list it and the files not yet deleted. The record SHALL get its earlier status back when the bucket still holds the original with the catalog's SHA-256 and size, and SHALL stay missing otherwise, and IceDepot SHALL say that the file may be partly deleted.

#### Scenario: Refused delete
- **WHEN** S3 refuses to delete the versions of the first of two files
- **THEN** neither file's catalog record is removed, the first is still recorded as verified, and both are listed as not deleted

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
