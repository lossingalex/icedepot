# archive-upload Specification

## Purpose

Defines how IceDepot carries out an archive plan: it uploads each planned file to the archive bucket, checks what S3 stored, records the result in the local catalog and writes the batch manifest, without ever overwriting an archived object or changing a local file.

## Requirements

### Requirement: Originals go to Deep Archive under their planned key
Each file planned for upload SHALL be stored at its planned key under `data/` with the storage class `DEEP_ARCHIVE`, and with the object metadata `icedepot-sha256` (lowercase hex), `icedepot-mtime` (modified time in nanoseconds since 1970, UTC), `icedepot-batch` (the batch ID) and `icedepot-schema` (`1`). When the file is a photo or video with a capture date of its own (from EXIF or the video's metadata), the metadata SHALL also hold `icedepot-captured`, the capture date as ISO 8601 text.

#### Scenario: Photo uploaded
- **WHEN** `Koh Samui/IMG_4821.HEIC` is archived in the collection `photos-2019`
- **THEN** the bucket holds `data/photos-2019/Koh Samui/IMG_4821.HEIC` in `DEEP_ARCHIVE` with its SHA-256, modified time, batch ID and schema `1` in the metadata

#### Scenario: Capture date in the metadata
- **WHEN** a JPEG taken at 2019-07-14 16:12:33 +07:00 is archived
- **THEN** its object metadata holds `icedepot-captured` `2019-07-14T16:12:33+07:00`

#### Scenario: No capture date of its own
- **WHEN** a PNG without EXIF is archived
- **THEN** its object metadata holds no `icedepot-captured`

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
An archive that has anything to upload or to record SHALL start a batch in the catalog with the bucket's name, record each object in that bucket, with its region, as `uploading` as soon as S3 has stored it and as `verified` once checked, and finish the batch with its finish time, the number of files and bytes uploaded and a short report. A failed file SHALL NOT stop the other files.

#### Scenario: Batch finished
- **WHEN** an archive of 3 new files totalling 30 bytes completes
- **THEN** the catalog holds a finished batch with the bucket's name, 3 files and 30 bytes, and 3 verified objects in that bucket that name that batch

#### Scenario: Same folder in a second bucket
- **WHEN** a folder archived in one bucket is archived again in another bucket
- **THEN** every file is uploaded to the second bucket under the same key, and the catalog holds each object once per bucket

### Requirement: Duplicates are recorded as aliases
Each file planned as a duplicate of an archived file SHALL be recorded as an alias of that object, with the file's modified time read when it was hashed. Each file planned as a duplicate of a file earlier in the batch SHALL be recorded the same way once that file's object is verified; if that object is not verified, the duplicate SHALL be reported as not archived. A path already recorded for that object SHALL NOT be recorded twice.

#### Scenario: Two copies in one folder
- **WHEN** `a.jpg` and `copy/a.jpg` have the same content and are archived together
- **THEN** one object is uploaded for `a.jpg`, and `copy/a.jpg` is recorded as its alias with its own modified time

### Requirement: Batch manifest
After the files of a batch are processed, IceDepot SHALL write `_manifests/<batch-id>.jsonl.gz` in `STANDARD`: gzip-compressed UTF-8 JSON lines, one per object verified in the batch (`"type": "object"`) and one per alias recorded (`"type": "alias"`). A batch that recorded nothing SHALL write no manifest. A batch whose manifest could not be written SHALL stay unfinished, and the next archive run SHALL write it.

#### Scenario: Manifest written
- **WHEN** a batch uploads `a.jpg` and records `copy/a.jpg` as its alias
- **THEN** the bucket holds the batch's manifest with one object line for `a.jpg` and one alias line for `copy/a.jpg`

#### Scenario: Manifest cannot be written
- **WHEN** S3 refuses the manifest upload
- **THEN** the objects stay verified in the catalog and the run says the manifest was not written

#### Scenario: Manifest written by the next run
- **WHEN** the manifest of a batch could not be written, and the person archives again
- **THEN** that run writes the manifest of the earlier batch first, with its objects and its aliases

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

### Requirement: Stopping a run
When the user stops an archive (Ctrl+C in the terminal, or a stop check that the caller passes, such as the page's Stop button, checked before each file), IceDepot SHALL stop, keep every object already verified, write the manifest for them, finish the batch with a report that says it was stopped, and report the run as stopped. Ctrl+C stops at once; a stop check stops before the next file. Running the same archive again SHALL carry on with the files not yet archived.

#### Scenario: Stopped after the first file
- **WHEN** the user stops an archive of 3 files after the first is verified
- **THEN** the manifest lists that file, the batch is finished and marked as stopped, and the next run uploads only the other 2

#### Scenario: Stopped by a stop check
- **WHEN** the caller's stop check turns true after the first of 3 files
- **THEN** no other file is uploaded, the manifest lists the first file, and the result says the run was stopped

### Requirement: Local files are only read
Archiving SHALL only read local files. It SHALL NOT delete, move, rename, trash or change any of them, whatever the outcome of the upload.

#### Scenario: Archive then check
- **WHEN** a folder is archived, with some uploads failing
- **THEN** every file in the folder is still there with the same content and modified time

### Requirement: Thumbnails after verification
IceDepot SHALL read a photo's or video's media metadata and make its thumbnails before uploading the original. It SHALL upload the thumbnails, and record the media and thumbnails in the catalog, only once the original is verified, including an original found already stored by an earlier run. A file that is not verified SHALL leave no thumbnail and no media record. A verified file SHALL be in the manifest even when the run stops while its thumbnails are stored.

#### Scenario: Photo archived
- **WHEN** `a.jpg` is uploaded and verified
- **THEN** its `s256.webp` is in `_thumbs/`, and the catalog holds its media record and its thumbnail

#### Scenario: Upload fails
- **WHEN** the upload of `a.jpg` fails
- **THEN** no thumbnail is stored for it and the catalog holds no media record for it

#### Scenario: Stopped during the thumbnails
- **WHEN** the user stops the run while the thumbnail of the verified `a.jpg` is being stored
- **THEN** the run's manifest lists `a.jpg`

### Requirement: Thumbnail writes
Each thumbnail write SHALL be conditional on no object existing at its key; when the key is taken, the object there SHALL be kept and recorded as the thumbnail. A thumbnail that cannot be stored SHALL be reported with the reason and SHALL NOT change the file's outcome.

#### Scenario: Thumbnail already there
- **WHEN** the bucket already holds the thumbnail of a photo with the same content
- **THEN** that thumbnail is kept unchanged and recorded for the new object

#### Scenario: S3 refuses a thumbnail
- **WHEN** S3 refuses the thumbnail upload of `a.jpg`
- **THEN** `a.jpg` stays uploaded and verified, and the summary says its thumbnail was not stored, with the reason

### Requirement: Unexpected error during a run
A run that ends on an error IceDepot does not expect SHALL still, when it can, write the manifest of the objects already verified and finish the batch marked as stopped, then report the error.

#### Scenario: Unexpected error after the first file
- **WHEN** an error IceDepot does not expect ends a run of 2 files after the first is verified
- **THEN** the manifest lists the first file, the batch is finished and marked as stopped, and the error is reported

### Requirement: Finish runs left unfinished
A batch that a run never finished (the program was closed or crashed) SHALL be finished by the next sync that saves a catalog or the next archive run of the same bucket, also one with nothing to upload: its manifest is written and the batch is marked as stopped and recovered. Batches recorded by a catalog rebuild are left alone. A batch whose manifest cannot be written SHALL stay unfinished for the next run. The run SHALL say which batches it finished and which it could not.

#### Scenario: Closed during a run
- **WHEN** the program is closed after the first of 3 files is verified, then the same folder is archived again
- **THEN** the new run writes the old batch's manifest listing the first file, finishes that batch, says so, and uploads the other 2

#### Scenario: Manifest refused
- **WHEN** S3 refuses the old batch's manifest
- **THEN** the batch stays unfinished, the run says it is tried again next time, and the new run goes on

### Requirement: Manifest of a run left unfinished
The manifest of a batch left unfinished SHALL be written from the catalog, with the same lines as a run writes, except `uploaded_in_batch`, which is the batch itself. When the bucket already holds that manifest, it SHALL be kept as it is. A batch that recorded nothing SHALL be finished with no manifest.

#### Scenario: Manifest already in the bucket
- **WHEN** the program was closed after the manifest was written and before the batch was finished
- **THEN** the next run keeps that manifest as it is and finishes the batch

#### Scenario: Nothing recorded
- **WHEN** the program was closed before any file of the batch was verified
- **THEN** the next run finishes the batch and writes no manifest for it

### Requirement: Plan and upload use the same bucket
An archive SHALL carry out a plan only in the bucket the plan was made for. A plan made for another bucket, or for no bucket, SHALL be refused before anything is uploaded or written to the catalog.

#### Scenario: Plan for another bucket
- **WHEN** a plan made for the bucket `A` is carried out in the bucket `B`
- **THEN** nothing is uploaded and the catalog is unchanged

### Requirement: Upload speed limit
An archive run SHALL accept an optional speed limit in megabits per second, from 0.1 to 10,000. With a limit, the bytes of each upload of an original SHALL be sent in small blocks, paced so the average rate stays at or under the limit, including within one part of a large file. A new limit SHALL apply from the next block. Thumbnails, previews and manifests SHALL NOT be paced. Without a limit, uploads SHALL be sent as fast as the line allows.

#### Scenario: Limited upload
- **WHEN** a 10 MB file is archived with a limit of 8 Mbit/s
- **THEN** sending it takes at least about 10 seconds, and S3 stores the same bytes with the same checksum

#### Scenario: Out of range
- **WHEN** a limit of 0 or of 20,000 Mbit/s is given
- **THEN** it is refused with a message giving the range, and nothing is uploaded

### Requirement: Pause and resume a run
An archive run SHALL be able to pause and resume. While paused, it SHALL send nothing new: a pause SHALL take effect before the next file or before the next part of a large file, never in the middle of a request. A large file paused between parts SHALL keep its unfinished upload, and resuming SHALL carry on from the next part. Stopping a paused run SHALL resume it first, so the stop takes effect as without a pause. Pausing SHALL NOT change what is archived, verified or recorded.

#### Scenario: Pause between files
- **WHEN** a run of 3 files is paused after the first file
- **THEN** no request for the second file is sent until it is resumed, and then the other 2 are archived and verified

#### Scenario: Pause between parts
- **WHEN** a run is paused during a file of 3 parts, after its first part
- **THEN** the second part is not sent until it is resumed, then the file is completed from its second part and verified

#### Scenario: Stop while paused
- **WHEN** the user stops a paused run
- **THEN** the run ends as a stopped run, after the current file

### Requirement: Long paths and files in use during an upload
On Windows, the upload SHALL open each file with the long path form when its path is 248 characters or more, and an upload of a file another program holds SHALL fail for that file only, saying it is in use by another program. The catalog SHALL keep the plain path.

#### Scenario: File locked at upload time
- **WHEN** another program holds a planned file open for itself when its upload starts
- **THEN** that file fails with the in-use reason, nothing is stored for it, and the other files go on

### Requirement: A copy is recorded for the file that is there
Before an archive run records a file as a copy of an archived one, it SHALL look that one up again by its key. When it is no longer verified in the catalog with the same SHA-256, the file SHALL be reported as not archived.

#### Scenario: Sync between plan and upload
- **WHEN** the catalog was replaced by a sync after the plan was made
- **THEN** each copy is recorded for the archived file with its content
