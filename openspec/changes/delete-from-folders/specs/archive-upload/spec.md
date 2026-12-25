# archive-upload Specification (delta)

## MODIFIED Requirements

### Requirement: Finish runs left unfinished
A batch that a run never finished (the program was closed or crashed) SHALL be finished by the next sync that saves a catalog or the next archive run of the same bucket, also one with nothing to upload: its manifest is written and the batch is marked as stopped and recovered. Batches recorded by a catalog rebuild are left alone. A batch whose manifest cannot be written SHALL stay unfinished for the next run. The run SHALL say which batches it finished and which it could not.

#### Scenario: Closed during a run
- **WHEN** the program is closed after the first of 3 files is verified, then the same folder is archived again
- **THEN** the new run writes the old batch's manifest listing the first file, finishes that batch, says so, and uploads the other 2

#### Scenario: Manifest refused
- **WHEN** S3 refuses the old batch's manifest
- **THEN** the batch stays unfinished, the run says it is tried again next time, and the new run goes on

### Requirement: Manifest lines
An object line SHALL hold the key, collection, relative path, size, SHA-256, modified time, CRC64NVME, version ID, storage class, batch ID and the batch named in the object's metadata. The object line of a photo, video or PDF SHALL also hold its media metadata and the key and size of each thumbnail stored for it. An alias line SHALL hold the object's key, the collection, the relative path, the SHA-256 and the modified time of the file found there and the batch ID.

#### Scenario: Object line
- **WHEN** `a.jpg` is uploaded and verified in batch `B`
- **THEN** its manifest line holds its key, collection, `a.jpg`, size, SHA-256, modified time, CRC64NVME, version ID, `DEEP_ARCHIVE`, and `B` as both batch ID and the batch from its metadata

#### Scenario: Photo with its media and thumbnail
- **WHEN** the photo `a.jpg` is uploaded, verified and its thumbnail stored
- **THEN** its manifest line also holds its kind, capture date and where it came from, width and height, and the key and size of `s256.webp`

#### Scenario: Alias line
- **WHEN** `copy/a.jpg` is recorded as an alias of `a.jpg` in batch `B`
- **THEN** its manifest line holds the key of `a.jpg`, the collection, `copy/a.jpg`, its SHA-256, its modified time and `B`

## ADDED Requirements

### Requirement: A copy is recorded for the file that is there
Before an archive run records a file as a copy of an archived one, it SHALL look that one up again by its key. When it is no longer verified in the catalog with the same SHA-256, the file SHALL be reported as not archived.

#### Scenario: Sync between plan and upload
- **WHEN** the catalog was replaced by a sync after the plan was made
- **THEN** each copy is recorded for the archived file with its content
