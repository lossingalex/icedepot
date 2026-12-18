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
For each file in order, IceDepot SHALL remove every version and delete marker of its exact key under `data/`, then the versions of its thumbnails and previews that no other file of the bucket with the same SHA-256 still uses, then its catalog records (object, other paths, photo details, thumbnails, search entry). Other keys, and local files, SHALL NOT be touched.

#### Scenario: Deleted file
- **WHEN** a confirmed delete of `data/photos/a.jpg` finishes
- **THEN** the bucket holds no version of it or of its thumbnails, the catalog and search no longer find it, and the other files are unchanged

#### Scenario: Shared content
- **WHEN** another archived file has the same SHA-256
- **THEN** the thumbnails stay and the plan says so

### Requirement: Stop at the first failure
When S3 refuses a delete or a version is left behind, IceDepot SHALL stop at that file, keep its catalog record, and list it and the files not yet deleted.

#### Scenario: Refused delete
- **WHEN** S3 refuses to delete the versions of the first of two files
- **THEN** neither file's catalog record is removed and both are listed as not deleted

### Requirement: Lock and snapshot
A delete SHALL hold the archive lock in `icedepot.json` while it runs, save a catalog snapshot afterwards when anything was deleted, and release the lock. When another computer holds the lock, nothing SHALL be deleted.

#### Scenario: Lock held elsewhere
- **WHEN** another computer holds the archive lock
- **THEN** IceDepot says so and deletes nothing
