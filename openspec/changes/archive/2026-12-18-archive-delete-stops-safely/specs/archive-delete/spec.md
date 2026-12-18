## MODIFIED Requirements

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
A delete SHALL hold the archive lock in `icedepot.json` while it runs, save a catalog snapshot afterwards when the catalog changed (a file deleted, or a record left missing), also when the run stopped on an error part way, and release the lock. When another computer holds the lock, nothing SHALL be deleted.

#### Scenario: Lock held elsewhere
- **WHEN** another computer holds the archive lock
- **THEN** IceDepot says so and deletes nothing

#### Scenario: Stopped part way
- **WHEN** the original of a file was removed and the run then stopped on an error
- **THEN** a catalog snapshot is saved before the lock is released

## ADDED Requirements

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
