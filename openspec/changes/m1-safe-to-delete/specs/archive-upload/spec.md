## MODIFIED Requirements

### Requirement: Catalog records during an archive
An archive that has anything to upload or to record SHALL start a batch in the catalog with the bucket's name, record each object as `uploading` as soon as S3 has stored it and as `verified` once checked, and finish the batch with its finish time, the number of files and bytes uploaded and a short report. A failed file SHALL NOT stop the other files.

#### Scenario: Batch finished
- **WHEN** an archive of 3 new files totalling 30 bytes completes
- **THEN** the catalog holds a finished batch with the bucket's name, 3 files and 30 bytes, and 3 verified objects that name that batch

### Requirement: Duplicates are recorded as aliases
Each file planned as a duplicate of an archived file SHALL be recorded as an alias of that object, with the file's modified time read when it was hashed. Each file planned as a duplicate of a file earlier in the batch SHALL be recorded the same way once that file's object is verified; if that object is not verified, the duplicate SHALL be reported as not archived. A path already recorded for that object SHALL NOT be recorded twice.

#### Scenario: Two copies in one folder
- **WHEN** `a.jpg` and `copy/a.jpg` have the same content and are archived together
- **THEN** one object is uploaded for `a.jpg`, and `copy/a.jpg` is recorded as its alias with its own modified time

### Requirement: Manifest lines
An object line SHALL hold the key, collection, relative path, size, SHA-256, modified time, CRC64NVME, version ID, storage class, batch ID and the batch named in the object's metadata. An alias line SHALL hold the object's key, the collection, the relative path, the modified time of the file found there and the batch ID.

#### Scenario: Object line
- **WHEN** `a.jpg` is uploaded and verified in batch `B`
- **THEN** its manifest line holds its key, collection, `a.jpg`, size, SHA-256, modified time, CRC64NVME, version ID, `DEEP_ARCHIVE`, and `B` as both batch ID and the batch from its metadata

#### Scenario: Alias line
- **WHEN** `copy/a.jpg` is recorded as an alias of `a.jpg` in batch `B`
- **THEN** its manifest line holds the key of `a.jpg`, the collection, `copy/a.jpg`, its modified time and `B`
