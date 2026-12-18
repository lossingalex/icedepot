## MODIFIED Requirements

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

## ADDED Requirements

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
