# archive-upload Specification

## Purpose

Defines how IceDepot carries out an archive plan: it uploads each planned file to the archive bucket, checks what S3 stored, records the result in the local catalog and writes the batch manifest, without ever overwriting an archived object or changing a local file.

## Requirements

### Requirement: Originals go to Deep Archive under their planned key
Each file planned for upload SHALL be stored at its planned key under `data/` with the storage class `DEEP_ARCHIVE`, and with the object metadata `icedepot-sha256` (lowercase hex), `icedepot-mtime` (modified time in nanoseconds since 1970, UTC), `icedepot-batch` (the batch ID) and `icedepot-schema` (`1`).

#### Scenario: Photo uploaded
- **WHEN** `Koh Samui/IMG_4821.HEIC` is archived in the collection `photos-2019`
- **THEN** the bucket holds `data/photos-2019/Koh Samui/IMG_4821.HEIC` in `DEEP_ARCHIVE` with its SHA-256, modified time, batch ID and schema `1` in the metadata

### Requirement: Full-object checksum on every upload
Every upload SHALL carry a full-object CRC64NVME checksum of the file for S3 to check on arrival, for single and multipart uploads alike. Files larger than 64 MiB SHALL be uploaded in parts of 64 MiB, or larger parts when needed to stay within 10,000 parts.

#### Scenario: Large video
- **WHEN** a 200 MiB video is archived
- **THEN** it is uploaded in 4 parts and S3 stores one full-object CRC64NVME checksum for the whole file

#### Scenario: Corrupted on the way
- **WHEN** S3 refuses an upload because the checksum does not match the bytes received
- **THEN** the file is reported as failed, is not recorded as verified, and the other files carry on

### Requirement: The uploaded bytes are the hashed bytes
IceDepot SHALL compute the SHA-256 of the bytes it sends while uploading. When that SHA-256, or the file's size or modified time, differs from the values read when the file was hashed, the upload SHALL NOT be finished, nothing SHALL be stored at the key, and the file SHALL be reported as changed since hashing.

#### Scenario: Photo edited during the archive
- **WHEN** a file is changed after it was hashed and before its upload finishes
- **THEN** no object is stored at its key, the catalog has no object for it, and the report lists it as changed, to archive again later

### Requirement: Never overwrite an object
Every write under `data/` and `_manifests/` SHALL be conditional on no object existing at the key, so S3 refuses to overwrite. When S3 refuses because the key is taken, IceDepot SHALL read that object's metadata: with the same `icedepot-sha256` and size it SHALL verify and record that object instead of uploading again; otherwise it SHALL give the file the next free numbered key (` (2)`, ` (3)` and so on, as in the plan) and try again.

#### Scenario: Earlier run stopped before writing the catalog
- **WHEN** the bucket already holds `data/photos/a.jpg` with the same SHA-256 and size as `a.jpg`, and the catalog does not know it
- **THEN** that object is kept as it is, checked and recorded as verified for `a.jpg` in the current batch, and its manifest line also names the batch in its metadata

#### Scenario: Key taken by other content
- **WHEN** the bucket holds `data/photos/a.jpg` with other content that the catalog does not know
- **THEN** that object is unchanged, and `a.jpg` is stored at `data/photos/a (2).jpg` and reported as renamed

### Requirement: Large files are not sent to a taken key
Before uploading a file that goes up in parts, IceDepot SHALL read the details of any object at its key and handle a taken key as above before sending any part. When the object there has the same SHA-256 and size, IceDepot SHALL check it against a checksum of the local file read on this computer, without sending the file.

#### Scenario: Large video already stored by an earlier run
- **WHEN** the bucket already holds the same 200 MiB video at its key, unknown to the catalog
- **THEN** no part is sent, the object is checked and recorded as verified

### Requirement: Each object is checked after upload
After each upload IceDepot SHALL read the object's details from S3 and compare its size, full-object CRC64NVME checksum, checksum type, storage class and `icedepot-sha256` with the local values. Only an object whose details all match SHALL be recorded as verified. A mismatch SHALL be reported with what differed.

#### Scenario: All details match
- **WHEN** a file is uploaded and S3 reports the same size, checksum, storage class and SHA-256
- **THEN** the catalog records the object as `verified`, with its storage class, checksum, version ID and upload time

#### Scenario: Checksum differs
- **WHEN** S3 reports a different CRC64NVME checksum for an uploaded object
- **THEN** the object stays `uploading` in the catalog and the report lists the file as not verified, with the reason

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

### Requirement: Batch manifest
After the files of a batch are processed, IceDepot SHALL write `_manifests/<batch-id>.jsonl.gz` in `STANDARD`: gzip-compressed UTF-8 JSON lines, one per object verified in the batch (`"type": "object"`) and one per alias recorded (`"type": "alias"`). A batch that recorded nothing SHALL write no manifest.

#### Scenario: Manifest written
- **WHEN** a batch uploads `a.jpg` and records `copy/a.jpg` as its alias
- **THEN** the bucket holds the batch's manifest with one object line for `a.jpg` and one alias line for `copy/a.jpg`

#### Scenario: Manifest cannot be written
- **WHEN** S3 refuses the manifest upload
- **THEN** the objects stay verified in the catalog and the report says the manifest was not written

### Requirement: Manifest lines
An object line SHALL hold the key, collection, relative path, size, SHA-256, modified time, CRC64NVME, version ID, storage class, batch ID and the batch named in the object's metadata. An alias line SHALL hold the object's key, the collection, the relative path, the modified time of the file found there and the batch ID.

#### Scenario: Object line
- **WHEN** `a.jpg` is uploaded and verified in batch `B`
- **THEN** its manifest line holds its key, collection, `a.jpg`, size, SHA-256, modified time, CRC64NVME, version ID, `DEEP_ARCHIVE`, and `B` as both batch ID and the batch from its metadata

#### Scenario: Alias line
- **WHEN** `copy/a.jpg` is recorded as an alias of `a.jpg` in batch `B`
- **THEN** its manifest line holds the key of `a.jpg`, the collection, `copy/a.jpg`, its modified time and `B`

### Requirement: Stopping a run
When the user stops an archive (Ctrl+C), IceDepot SHALL stop at once, keep every object already verified, write the manifest for them, finish the batch with a report that says it was stopped, and report the run as stopped. Running the same archive again SHALL carry on with the files not yet archived.

#### Scenario: Stopped after the first file
- **WHEN** the user stops an archive of 3 files after the first is verified
- **THEN** the manifest lists that file, the batch is finished and marked as stopped, and the next run uploads only the other 2

### Requirement: Local files are only read
Archiving SHALL only read local files. It SHALL NOT delete, move, rename, trash or change any of them, whatever the outcome of the upload.

#### Scenario: Archive then check
- **WHEN** a folder is archived, with some uploads failing
- **THEN** every file in the folder is still there with the same content and modified time
