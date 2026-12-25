## MODIFIED Requirements

### Requirement: Originals go to Deep Archive under their planned key
Each file planned for upload SHALL be stored at its planned key under `data/` with the storage class `DEEP_ARCHIVE`, and with the object metadata `icedepot-sha256` (lowercase hex), `icedepot-mtime` (modified time in nanoseconds since 1970, UTC), `icedepot-batch` (the batch ID) and `icedepot-schema` (`1`). When the file is a photo or video with a capture date of its own (from EXIF or the video's metadata), the metadata SHALL also hold `icedepot-captured`, the capture date as ISO 8601 text.

#### Scenario: Photo uploaded
- **WHEN** `Koh Samui/IMG_4821.HEIC` is archived into the folder `photos-2019`
- **THEN** the bucket holds `data/photos-2019/Koh Samui/IMG_4821.HEIC` in `DEEP_ARCHIVE` with its SHA-256, modified time, batch ID and schema `1` in the metadata

#### Scenario: Capture date in the metadata
- **WHEN** a JPEG taken at 2019-07-14 16:12:33 +07:00 is archived
- **THEN** its object metadata holds `icedepot-captured` `2019-07-14T16:12:33+07:00`

#### Scenario: No capture date of its own
- **WHEN** a PNG without EXIF is archived
- **THEN** its object metadata holds no `icedepot-captured`
