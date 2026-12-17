## MODIFIED Requirements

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

### Requirement: Manifest lines
An object line SHALL hold the key, collection, relative path, size, SHA-256, modified time, CRC64NVME, version ID, storage class, batch ID and the batch named in the object's metadata. The object line of a photo or video SHALL also hold its media metadata and the key and size of each thumbnail stored for it. An alias line SHALL hold the object's key, the collection, the relative path, the modified time of the file found there and the batch ID.

#### Scenario: Object line
- **WHEN** `a.jpg` is uploaded and verified in batch `B`
- **THEN** its manifest line holds its key, collection, `a.jpg`, size, SHA-256, modified time, CRC64NVME, version ID, `DEEP_ARCHIVE`, and `B` as both batch ID and the batch from its metadata

#### Scenario: Photo with its media and thumbnail
- **WHEN** the photo `a.jpg` is uploaded, verified and its thumbnail stored
- **THEN** its manifest line also holds its kind, capture date and where it came from, width and height, and the key and size of `s256.webp`

#### Scenario: Alias line
- **WHEN** `copy/a.jpg` is recorded as an alias of `a.jpg` in batch `B`
- **THEN** its manifest line holds the key of `a.jpg`, the collection, `copy/a.jpg`, its modified time and `B`

## ADDED Requirements

### Requirement: Thumbnails after verification
IceDepot SHALL read a photo's or video's media metadata and make its thumbnails before uploading the original. It SHALL upload the thumbnails, and record the media and thumbnails in the catalog, only once the original is verified, including an original found already stored by an earlier run. A file that is not verified SHALL leave no thumbnail and no media record.

#### Scenario: Photo archived
- **WHEN** `a.jpg` is uploaded and verified
- **THEN** its `s256.webp` is in `_thumbs/`, and the catalog holds its media record and its thumbnail

#### Scenario: Upload fails
- **WHEN** the upload of `a.jpg` fails
- **THEN** no thumbnail is stored for it and the catalog holds no media record for it

### Requirement: Thumbnail writes
Each thumbnail write SHALL be conditional on no object existing at its key; when the key is taken, the object there SHALL be kept and recorded as the thumbnail. A thumbnail that cannot be stored SHALL be reported with the reason and SHALL NOT change the file's outcome.

#### Scenario: Thumbnail already there
- **WHEN** the bucket already holds the thumbnail of a photo with the same content
- **THEN** that thumbnail is kept unchanged and recorded for the new object

#### Scenario: S3 refuses a thumbnail
- **WHEN** S3 refuses the thumbnail upload of `a.jpg`
- **THEN** `a.jpg` stays uploaded and verified, and the summary says its thumbnail was not stored, with the reason
