# thumbnails Specification

## Purpose

Make small thumbnails of archived photos and videos and record their capture dates and other media details, so the archive can be browsed by date without restoring anything.

## Requirements

### Requirement: Photos and videos by extension
IceDepot SHALL treat files ending in `.jpg`, `.jpeg`, `.jpe`, `.png`, `.heic`, `.heif`, `.webp`, `.tif` or `.tiff` as photos and files ending in `.mp4`, `.mov` or `.m4v` as videos, whatever the case of the extension. Other files SHALL get no thumbnail and no media record.

#### Scenario: Upper-case extension
- **WHEN** `IMG_4821.HEIC` and `clip.MOV` are archived
- **THEN** the first is handled as a photo and the second as a video

#### Scenario: Document
- **WHEN** `notes.pdf` is archived
- **THEN** it gets no thumbnail and no media record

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

### Requirement: Video poster and thumbnail
Each archived video SHALL get a poster frame in WebP whose longer side is at most 640 pixels and a grid thumbnail of at most 256 pixels from the same frame, taken one second in, or at the start for a video shorter than two seconds, upright as the video plays. The frame SHALL be read with the ffmpeg program bundled with IceDepot's dependencies, run as a separate process that may open only local files and pipes.

#### Scenario: Phone video
- **WHEN** a 10-second MP4 video of 1920 × 1080 is archived
- **THEN** it gets a 640 × 360 poster and a 256 × 144 grid thumbnail

#### Scenario: ffmpeg not available
- **WHEN** the bundled ffmpeg cannot be started
- **THEN** the video is still archived, without poster or thumbnail, and the archive summary says why

### Requirement: Media metadata
For each archived photo and video, IceDepot SHALL record its kind, capture date and where the date came from, and width and height as shown. When the file holds them, it SHALL also record the camera, lens, GPS latitude and longitude, and for videos the duration in seconds.

#### Scenario: Photo with GPS
- **WHEN** a JPEG with a GPS position of 7° 53' 24" N, 98° 23' 52.8" E taken with a "Apple iPhone 12" is archived
- **THEN** its position is about 7.89, 98.398 and its camera is "Apple iPhone 12"

### Requirement: Capture date sources
A photo's capture date SHALL come from EXIF `DateTimeOriginal`, with `OffsetTimeOriginal` when given, else EXIF `DateTime`. A video's SHALL come from its QuickTime creation date, else its `creation_time`. Dates before 1900 or more than a year in the future SHALL be ignored.

#### Scenario: Photo with EXIF date
- **WHEN** a JPEG with `DateTimeOriginal` 2019:07:14 16:12:33 and offset +07:00 is archived
- **THEN** its capture date is `2019-07-14T16:12:33+07:00` from `exif`

#### Scenario: Video date
- **WHEN** an MP4 whose `creation_time` is 2019-07-14T09:12:33Z and whose duration is 10 seconds is archived
- **THEN** its capture date is `2019-07-14T09:12:33Z` from `video` and its duration is 10 seconds

### Requirement: File date when there is no capture date
When a photo or video holds no usable capture date, its capture date SHALL be its modified time as read by the scan, in the computer's time zone with its offset, marked as coming from the `file`.

#### Scenario: Screenshot without EXIF
- **WHEN** a PNG with no EXIF, modified at 2020-01-01 23:30 UTC, is archived on a computer set to Sydney time
- **THEN** its capture date is `2020-01-02T10:30:00+11:00` from `file`

### Requirement: Thumbnails never stop an archive
A file whose thumbnail or metadata cannot be made SHALL still be archived and verified as any other file. The reason SHALL be kept for the archive summary, and the media record SHALL hold what could be read, with the file date when no capture date was read.

#### Scenario: Damaged photo
- **WHEN** a file named `broken.jpg` is not a readable picture
- **THEN** it is archived and verified, has no thumbnail, and the summary names it with the reason

### Requirement: Making thumbnails only reads the file
Making thumbnails and reading media metadata SHALL only read the local file. It SHALL write no temporary file and SHALL make no network call.

#### Scenario: Folder after the archive
- **WHEN** a folder of photos and videos is archived
- **THEN** the folder holds the same files with the same content and modified times, and nothing else

### Requirement: Where thumbnails are stored
Thumbnails SHALL be stored in the archive bucket at `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.webp`, where the SHA-256 is the original file's and the variant is `s256` or `poster`, in `STANDARD`, with the content type `image/webp`, the metadata `icedepot-sha256` and `icedepot-schema`, and a CRC64NVME checksum. Files with the same content SHALL share one set of thumbnails.

#### Scenario: Photo thumbnail key
- **WHEN** a photo whose SHA-256 starts with `3f9a` is archived
- **THEN** its thumbnail is at `_thumbs/3f/3f9a…/s256.webp` in `STANDARD`

### Requirement: Pictures too large for a thumbnail
A picture with more pixels than the picture library's safe limit SHALL get no thumbnail, its width and height SHALL still be recorded, and the summary SHALL list it as too large. A JPEG, which is decoded at a reduced size, SHALL get a thumbnail up to twice that limit.

#### Scenario: Huge PNG
- **WHEN** a PNG with more pixels than the safe limit, and less than twice it, is archived
- **THEN** it is archived and verified, has no thumbnail, and the summary says it is too large

#### Scenario: Large camera JPEG
- **WHEN** a JPEG with more pixels than the safe limit, and less than twice it, is archived
- **THEN** it gets its thumbnail
