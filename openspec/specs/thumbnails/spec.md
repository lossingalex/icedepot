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
Each archived photo SHALL get a grid thumbnail in WebP whose longer side is at most 256 pixels, with the aspect ratio kept, turned upright from the photo's orientation. The thumbnail SHALL hold no EXIF or GPS data, SHALL keep the photo's transparency, and SHALL show 16-bit pictures with their tones. HEIC and HEIF thumbnails SHALL be made on macOS only, by macOS Quick Look; on Windows and Linux they SHALL get none, with that reason.

#### Scenario: Portrait photo
- **WHEN** a 4032 × 3024 JPEG photo with an EXIF orientation of 6 (turned 90 degrees) is archived
- **THEN** its thumbnail is a WebP of 192 × 256 pixels with no EXIF data, and its width and height are 3024 × 4032

#### Scenario: HEIC photo
- **WHEN** a portrait HEIC photo of 3024 × 4032 is archived on macOS
- **THEN** its thumbnail is a WebP of 192 × 256 pixels made from Quick Look's picture

#### Scenario: Phone HEIC with an orientation
- **WHEN** a HEIC photo stored as 4032 × 3024 with an orientation of 6 is archived on Windows or Linux
- **THEN** it is archived with no thumbnail, the reason is "HEIC thumbnails are made on macOS only", and its width and height (3024 × 4032) and capture date are still recorded

#### Scenario: 16-bit grey PNG
- **WHEN** a 16-bit grey PNG going from black to near white is archived
- **THEN** its thumbnail goes from black to near white, not all white

#### Scenario: Palette PNG with transparency
- **WHEN** a palette PNG whose left half is transparent is archived
- **THEN** the left half of its thumbnail is transparent

### Requirement: Video poster and thumbnail
Each archived video SHALL get a WebP poster of at most 640 pixels and a grid thumbnail of at most 256 pixels from the same picture, upright as the video plays. On macOS the picture SHALL come from Quick Look. On Windows and Linux it SHALL come from an ffmpeg the user installed (on the PATH, else from the optional `video` extra), one second in or at the start for a video under two seconds, run as a separate process that may open only local files and pipes.

#### Scenario: Phone video
- **WHEN** a 10-second MP4 video of 1920 × 1080 is archived on Linux with ffmpeg installed
- **THEN** it gets a 640 × 360 poster and a 256 × 144 grid thumbnail

#### Scenario: Video on macOS
- **WHEN** a video is archived on macOS
- **THEN** its poster and thumbnail come from Quick Look and ffmpeg is never run

#### Scenario: ffmpeg not available
- **WHEN** a video is archived on a Windows or Linux computer with no ffmpeg
- **THEN** it is archived with no poster or thumbnail, its capture date is still recorded, and the summary gives the reason and points to the Limitations section of the README

### Requirement: Media metadata
For each archived photo and video, IceDepot SHALL record its kind, capture date and where the date came from, and width and height as shown. When the file holds them, it SHALL also record the camera, lens, GPS latitude and longitude, and for videos the duration in seconds. These details SHALL be read from the file itself, with no outside program, on every system.

#### Scenario: Photo with GPS
- **WHEN** a JPEG with a GPS position of 7° 53' 24" N, 98° 23' 52.8" E taken with a "Apple iPhone 12" is archived
- **THEN** its position is about 7.89, 98.398 and its camera is "Apple iPhone 12"

#### Scenario: Phone video without ffmpeg
- **WHEN** an iPhone MOV whose QuickTime creation date is 2019-07-14T16:12:33+0700, turned a quarter turn, 1920 × 1080 stored, is archived on Linux with no ffmpeg
- **THEN** its capture date is `2019-07-14T16:12:33+07:00`, its width and height are 1080 × 1920, and its camera and place are recorded

### Requirement: Capture date sources
A photo's capture date SHALL come from EXIF `DateTimeOriginal`, with `OffsetTimeOriginal` when given, else EXIF `DateTime`. A video's SHALL come from its QuickTime creation date, else its `creation_time`. Dates before 1900 or more than a year in the future SHALL be ignored.

#### Scenario: Photo with EXIF date
- **WHEN** a JPEG with `DateTimeOriginal` 2019:07:14 16:12:33 and offset +07:00 is archived
- **THEN** its capture date is `2019-07-14T16:12:33+07:00` from `exif`

#### Scenario: Video date
- **WHEN** an MP4 whose `creation_time` is 2019-07-14T09:12:33Z and whose duration is 10 seconds is archived
- **THEN** its capture date is `2019-07-14T09:12:33Z` from `video` and its duration is 10 seconds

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

### Requirement: Making thumbnails only reads the file
Making thumbnails and previews and reading media metadata SHALL only read the local file and SHALL make no network call. A system tool that writes its thumbnail, picture or clip to a file SHALL write it only into a private temporary folder that is removed right after. Nothing SHALL be written next to the user's files.

#### Scenario: Folder after the archive
- **WHEN** a folder of photos and videos is archived
- **THEN** the folder holds the same files with the same content and modified times, and nothing else

#### Scenario: Quick Look output
- **WHEN** Quick Look makes the thumbnail of a HEIC photo on macOS
- **THEN** it writes into a new temporary folder outside the photo's folder, and that folder no longer exists once the thumbnail is read

#### Scenario: Clip output
- **WHEN** ffmpeg or `avconvert` makes a video's clip
- **THEN** it writes into a new temporary folder outside the video's folder, and that folder no longer exists once the clip is read

### Requirement: Where thumbnails are stored
Thumbnails and previews SHALL be stored in the archive bucket at `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>`, where the SHA-256 is the original file's, in `STANDARD`, with the metadata `icedepot-sha256` and `icedepot-schema`, and a CRC64NVME checksum. Files with the same content SHALL share one set of thumbnails and previews.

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

### Requirement: Photo preview
When photo previews are on, each archived photo that gets a grid thumbnail SHALL also get a preview in WebP whose longer side is at most the size chosen for the archive, 512 pixels (variant `p512`, the default) or 1024 pixels (variant `p1024`), kept in proportion, upright, with no EXIF or GPS data, from the same picture as its grid thumbnail. A HEIC or HEIF photo SHALL get one on macOS only, from Quick Look, as for its thumbnail. A video SHALL get no photo preview: its poster is its still.

#### Scenario: Large photo
- **WHEN** a 4032 × 3024 JPEG is archived with photo previews on and the default size
- **THEN** it gets a 512 × 384 WebP preview `p512` with no EXIF data, beside its 256 × 192 grid thumbnail

#### Scenario: Larger size chosen
- **WHEN** a 4032 × 3024 JPEG is archived with the 1024-pixel size
- **THEN** it gets a 1024 × 768 WebP preview `p1024` and no `p512`

#### Scenario: Small photo
- **WHEN** a 400 × 300 PNG is archived with photo previews on
- **THEN** its preview is 400 × 300

#### Scenario: HEIC off macOS
- **WHEN** a HEIC photo is archived on Linux
- **THEN** it gets no preview and no thumbnail, with the HEIC reason

### Requirement: Video preview clip
When video clips are on, each archived video SHALL also get a preview clip that plays without a restore: its first seconds, 5 (variant `clip480-5s`, the default) or 10 (variant `clip480`) as chosen for the archive, all of it when shorter, as an MP4 with H.264 video, upright as the video plays, at most 480 pixels on its shorter side, and the sound as AAC when the video has sound. A clip that is empty, is not an MP4, or is over 20 MB SHALL be dropped with the reason.

#### Scenario: Phone video
- **WHEN** a 30-second MP4 of 1920 × 1080 with sound is archived on Linux with ffmpeg installed and the default length
- **THEN** it gets a clip `clip480-5s` of about 5 seconds, 854 × 480, H.264 with AAC sound

#### Scenario: Longer clip chosen
- **WHEN** the same video is archived with the 10-second length
- **THEN** it gets a clip `clip480` of about 10 seconds and no `clip480-5s`

#### Scenario: Portrait video
- **WHEN** a video shown as 1080 × 1920 is archived on Linux with ffmpeg installed
- **THEN** its clip is 480 × 854

### Requirement: Clip tools
On Windows and Linux the clip SHALL come from an ffmpeg the user installed (on the PATH, else from the optional `video` extra), run as a separate process that may open only local files and pipes, with the video's metadata left out. When that ffmpeg has no H.264 encoder IceDepot can use, or there is no ffmpeg, the video SHALL get no clip, with the reason. On macOS the clip SHALL come from Apple's `avconvert` (640 × 480 preset), part of macOS.

#### Scenario: No metadata in the clip
- **WHEN** a video with a creation date is archived on Linux with ffmpeg installed
- **THEN** its clip holds no creation date

#### Scenario: ffmpeg without x264
- **WHEN** the user's ffmpeg has no `libx264` but has another H.264 encoder IceDepot knows
- **THEN** the clip is made with that encoder

#### Scenario: No ffmpeg
- **WHEN** a video is archived on Linux with no ffmpeg
- **THEN** it is archived and verified with no clip, and the reason is the missing ffmpeg

#### Scenario: Video on macOS
- **WHEN** a video is archived on macOS
- **THEN** its clip comes from `avconvert` and ffmpeg is never run

### Requirement: Previews chosen per archive
Photo previews (which cover PDFs too) and video clips SHALL each be on by default and each be turned off for one archive when the user chooses. For that archive the photo preview size SHALL be 512 pixels, or 1024 when chosen, and the clip length 5 seconds, or 10 when chosen; no other value SHALL be accepted. When off, previews SHALL NOT be made, stored or counted in the estimate. Grid thumbnails and posters SHALL be made either way.

#### Scenario: Clips off
- **WHEN** a folder with a video is archived with video clips off
- **THEN** the video gets its poster and grid thumbnail and no clip

#### Scenario: Other size refused
- **WHEN** an archive is asked for a 2048-pixel photo preview
- **THEN** it is refused before any file is read

### Requirement: Previews never stop an archive
A preview that cannot be made or stored SHALL NOT change the file's outcome: the original SHALL still be archived and verified, its thumbnails and media record kept, and the reason kept for the archive summary.

#### Scenario: Clip refused by S3
- **WHEN** S3 refuses the clip upload of `a.mp4`
- **THEN** `a.mp4` stays uploaded and verified with its poster, and the summary says its preview was not stored, with the reason

### Requirement: Variant file types
The variants `s256`, `poster`, `p512`, `p1024` and `p1600` SHALL be stored with the extension `webp` and the content type `image/webp`, and `clip480-5s` and `clip480` with the extension `mp4` and the content type `video/mp4`.

#### Scenario: Clip key
- **WHEN** a video whose SHA-256 starts with `7c01` is archived with the default clip
- **THEN** its clip is at `_thumbs/7c/7c01…/clip480-5s.mp4` in `STANDARD`, with the content type `video/mp4`

### Requirement: Video header dates out of range
When a video's movie header holds a creation time that is not a valid date (past the year 9999), IceDepot SHALL treat that date as unknown and SHALL still record the video's other details and make its poster and thumbnail.

#### Scenario: Header date past 9999
- **WHEN** a MOV whose movie header creation time is 2^63 seconds after 1904 is read
- **THEN** its creation date is unknown and its duration, width and height are read

### Requirement: PDF first-page thumbnail
Each archived PDF SHALL get a grid thumbnail `s256` of its first page and, when photo previews are on, a preview of it at the photo preview size chosen (`p512` or `p1024`), made as for a photo: upright as the page is shown, on white, in WebP. A media record of kind `other` with the file date SHALL be kept for it.

#### Scenario: Letter
- **WHEN** a PDF whose first page is A4 portrait is archived with the default choices
- **THEN** it gets a 181 × 256 grid thumbnail and a 362 × 512 preview of that page

#### Scenario: Photo previews off
- **WHEN** a PDF is archived with photo previews off
- **THEN** it gets its grid thumbnail and no preview

### Requirement: PDF pages drawn apart
The PDF page SHALL be drawn by IceDepot's own Python in a separate process, isolated from the environment, with the same time limit as the other thumbnail tools. It SHALL only read the file, write nothing to disk and make no network call. A PDF that cannot be drawn (damaged, protected by a password, with no page, or too slow) SHALL be archived and verified with no thumbnail and the reason.

#### Scenario: Damaged PDF
- **WHEN** a file named `broken.pdf` that is not a PDF is archived
- **THEN** it is archived and verified, has no thumbnail, and the summary says the PDF cannot be read

### Requirement: Archives with mixed previews
One archive SHALL be able to hold photo previews `p512`, `p1024` and the `p1600` of earlier versions (no longer made), and clips of both lengths. Where a still or clip is shown, shared or fetched, IceDepot SHALL use the largest stored photo still (`p1600`, `p1024`, `p512`, then `s256`), a video's poster (then `s256`), and the longest stored clip (`clip480`, then `clip480-5s`). A later run with other choices SHALL NOT replace or remove a stored preview.

#### Scenario: Mixed folder
- **WHEN** one folder holds a photo with `p1600`, one with `p1024`, one with `p512`, a video with `clip480` and a video with `clip480-5s`
- **THEN** the grid, the lightbox and `icedepot preview` use each file's own stored variant

#### Scenario: Same content, two sizes
- **WHEN** a photo's content has both `p1600` and `p512` recorded
- **THEN** its still is `p1600`, and deleting the file deletes both

### Requirement: Pictures are read as what they are
A picture SHALL be opened only as one of the picture formats IceDepot makes thumbnails of, whatever its name says. No other program SHALL be started to read a picture's content, except macOS Quick Look for HEIC photos.

#### Scenario: PostScript named like a photo
- **WHEN** a PostScript file named `photo.jpg` is archived on a computer with Ghostscript
- **THEN** it is archived with no thumbnail, and Ghostscript is not started

#### Scenario: Phone photo with two pictures
- **WHEN** a JPEG that holds a second, small picture (MPO) is archived
- **THEN** it gets its thumbnail as fast as other JPEGs, and up to the same size

### Requirement: Videos are read as what they are
ffmpeg SHALL read a file only as one of the video formats IceDepot knows, never as a list that names other files.

#### Scenario: A list named like a video
- **WHEN** a text file that names other files is archived as `clip.mp4`
- **THEN** it is archived, and gets no thumbnail and no clip, and the files it names are not read
