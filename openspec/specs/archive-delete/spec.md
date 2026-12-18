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

#### Scenario: Thumbnail record naming another file
- **WHEN** the catalog lists `data/photos/b.jpg` as a thumbnail of `data/photos/a.jpg`, and the person deletes `a.jpg`
- **THEN** `b.jpg` keeps every version, and the plan names `data/photos/b.jpg` as a recorded key that is not deleted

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

### Requirement: Thumbnail keys come from the content
The thumbnails and previews deleted with a file SHALL be only the standard keys `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>` of the file's SHA-256, for the variants `s256`, `p1600`, `poster` and `clip480` recorded for it. A recorded key that is not the standard one for its file and variant, or an unknown variant, SHALL NOT be deleted, and the plan SHALL name it.

#### Scenario: Planted key in a downloaded snapshot
- **WHEN** a snapshot made on another computer records `data/photos/b.jpg` as the `s256` of `a.jpg`, this computer syncs, and the person deletes `a.jpg`
- **THEN** the sync drops that record, and `b.jpg` keeps every version

#### Scenario: Unknown variant
- **WHEN** the catalog records a thumbnail of `a.jpg` under a variant IceDepot does not make
- **THEN** the plan names its key and the delete leaves it

### Requirement: Checks before deleting
Before writing the deletion record, IceDepot SHALL check every planned file: its key SHALL be under `data/`, each thumbnail or preview key under the file's own `_thumbs/<first two characters>/<SHA-256>/`, and an object at its key SHALL have the catalog's SHA-256 (`icedepot-sha256`) and size. When a check fails, or the object cannot be checked, IceDepot SHALL say which file and why, and write and delete nothing.

#### Scenario: Object with other content
- **WHEN** the object at `data/photos/a.jpg` has another SHA-256 or size than the catalog records
- **THEN** IceDepot says the catalog does not match the bucket, and nothing is written or deleted

#### Scenario: File missing from the bucket
- **WHEN** the catalog records the file as missing and the bucket has no current object at its key
- **THEN** the checks pass, and the delete removes any version left and the catalog records
