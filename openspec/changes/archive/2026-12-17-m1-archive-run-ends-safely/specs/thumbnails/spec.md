## MODIFIED Requirements

### Requirement: File date when there is no capture date
When a photo or video holds no usable capture date, its capture date SHALL be its modified time as read by the scan, in the computer's time zone with its offset, marked as coming from the `file`. Any modified time SHALL give a date, also one at or before 1 January 1970 on Windows: when the computer cannot give its time zone's offset on that date, the offset it has today SHALL be used, and failing that, UTC.

#### Scenario: Screenshot without EXIF
- **WHEN** a PNG with no EXIF, modified at 2020-01-01 23:30 UTC, is archived on a computer set to Sydney time
- **THEN** its capture date is `2020-01-02T10:30:00+11:00` from `file`

#### Scenario: Modified before 1970
- **WHEN** a video with no capture date has a modified time of 1 January 1904
- **THEN** it is archived and verified, and its capture date is that time from `file`

### Requirement: Thumbnails never stop an archive
A file whose thumbnail or metadata cannot be made SHALL still be archived and verified as any other file, whatever the error. The reason SHALL be kept for the archive summary, and the media record SHALL hold what could be read, with the file date when no capture date was read.

#### Scenario: Damaged photo
- **WHEN** a file named `broken.jpg` is not a readable picture
- **THEN** it is archived and verified, has no thumbnail, and the summary names it with the reason

#### Scenario: Unexpected error while reading the media
- **WHEN** reading a photo's metadata fails with an error IceDepot does not expect
- **THEN** the photo is archived and verified, and the summary names it with the reason
