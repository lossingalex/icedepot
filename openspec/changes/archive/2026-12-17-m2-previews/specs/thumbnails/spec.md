## ADDED Requirements

### Requirement: Photo preview
When photo previews are on, each archived photo that gets a grid thumbnail SHALL also get a preview in WebP whose longer side is at most 1600 pixels, with the aspect ratio kept, turned upright, with no EXIF or GPS data, made from the same picture as its grid thumbnail. A HEIC or HEIF photo SHALL get one on macOS only, from Quick Look, as for its thumbnail. A video SHALL get no photo preview: its poster is its still.

#### Scenario: Large photo
- **WHEN** a 4032 × 3024 JPEG is archived with photo previews on
- **THEN** it gets a 1600 × 1200 WebP preview with no EXIF data, beside its 256 × 192 grid thumbnail

#### Scenario: Small photo
- **WHEN** a 400 × 300 PNG is archived with photo previews on
- **THEN** its preview is 400 × 300

#### Scenario: HEIC off macOS
- **WHEN** a HEIC photo is archived on Linux
- **THEN** it gets no preview and no thumbnail, with the HEIC reason

### Requirement: Video preview clip
When video clips are on, each archived video SHALL also get a preview clip that plays without a restore: its first 10 seconds (all of it when shorter), as an MP4 with H.264 video, upright as the video plays, at most 480 pixels on its shorter side, and the sound as AAC when the video has sound. A clip that is empty, is not an MP4, or is over 20 MB SHALL be dropped with the reason.

#### Scenario: Phone video
- **WHEN** a 30-second MP4 of 1920 × 1080 with sound is archived on Linux with ffmpeg installed
- **THEN** it gets a clip of about 10 seconds, 854 × 480, H.264 with AAC sound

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
Photo previews and video clips SHALL each be on by default and SHALL each be turned off for one archive when the user chooses. When off, they SHALL NOT be made, stored or counted in the estimate. Grid thumbnails and posters SHALL be made either way.

#### Scenario: Clips off
- **WHEN** a folder with a video is archived with video clips off
- **THEN** the video gets its poster and grid thumbnail and no clip

### Requirement: Previews never stop an archive
A preview that cannot be made or stored SHALL NOT change the file's outcome: the original SHALL still be archived and verified, its thumbnails and media record kept, and the reason kept for the archive summary.

#### Scenario: Clip refused by S3
- **WHEN** S3 refuses the clip upload of `a.mp4`
- **THEN** `a.mp4` stays uploaded and verified with its poster, and the summary says its preview was not stored, with the reason

### Requirement: Variant file types
The variants `s256`, `poster` and `p1600` SHALL be stored with the extension `webp` and the content type `image/webp`, and `clip480` with the extension `mp4` and the content type `video/mp4`.

#### Scenario: Clip key
- **WHEN** a video whose SHA-256 starts with `7c01` is archived with a clip
- **THEN** its clip is at `_thumbs/7c/7c01…/clip480.mp4` in `STANDARD`, with the content type `video/mp4`

## MODIFIED Requirements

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
