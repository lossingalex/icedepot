## MODIFIED Requirements

### Requirement: Photo thumbnail
Each archived photo SHALL get a grid thumbnail in WebP whose longer side is at most 256 pixels, with the aspect ratio kept, turned upright from the photo's EXIF orientation. The thumbnail SHALL hold no EXIF or GPS data, SHALL keep the photo's transparency, and SHALL show 16-bit pictures with their tones. HEIC and HEIF photos SHALL be supported on macOS, Windows and Linux.

#### Scenario: Portrait photo
- **WHEN** a 4032 × 3024 JPEG photo with an EXIF orientation of 6 (turned 90 degrees) is archived
- **THEN** its thumbnail is a WebP of 192 × 256 pixels with no EXIF data, and its width and height are 3024 × 4032

#### Scenario: HEIC photo
- **WHEN** a portrait HEIC photo of 3024 × 4032 is archived
- **THEN** its thumbnail is a WebP of 192 × 256 pixels

#### Scenario: Phone HEIC with an orientation
- **WHEN** a HEIC photo stored as 4032 × 3024 with an orientation of 6 is archived
- **THEN** its thumbnail is upright, 192 × 256 pixels, and its width and height are 3024 × 4032

#### Scenario: 16-bit grey PNG
- **WHEN** a 16-bit grey PNG going from black to near white is archived
- **THEN** its thumbnail goes from black to near white, not all white

#### Scenario: Palette PNG with transparency
- **WHEN** a palette PNG whose left half is transparent is archived
- **THEN** the left half of its thumbnail is transparent

### Requirement: File date when there is no capture date
When a photo or video holds no usable capture date, its capture date SHALL be its modified time as read by the scan, in the computer's time zone with its offset, marked as coming from the `file`.

#### Scenario: Screenshot without EXIF
- **WHEN** a PNG with no EXIF, modified at 2020-01-01 23:30 UTC, is archived on a computer set to Sydney time
- **THEN** its capture date is `2020-01-02T10:30:00+11:00` from `file`

## ADDED Requirements

### Requirement: Pictures too large for a thumbnail
A picture with more pixels than the picture library's safe limit SHALL get no thumbnail, its width and height SHALL still be recorded, and the summary SHALL list it as too large. A JPEG, which is decoded at a reduced size, SHALL get a thumbnail up to twice that limit.

#### Scenario: Huge PNG
- **WHEN** a PNG with more pixels than the safe limit, and less than twice it, is archived
- **THEN** it is archived and verified, has no thumbnail, and the summary says it is too large

#### Scenario: Large camera JPEG
- **WHEN** a JPEG with more pixels than the safe limit, and less than twice it, is archived
- **THEN** it gets its thumbnail
