## MODIFIED Requirements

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

### Requirement: Previews chosen per archive
Photo previews (which cover PDFs too) and video clips SHALL each be on by default and each be turned off for one archive when the user chooses. For that archive the photo preview size SHALL be 512 pixels, or 1024 when chosen, and the clip length 5 seconds, or 10 when chosen; no other value SHALL be accepted. When off, previews SHALL NOT be made, stored or counted in the estimate. Grid thumbnails and posters SHALL be made either way.

#### Scenario: Clips off
- **WHEN** a folder with a video is archived with video clips off
- **THEN** the video gets its poster and grid thumbnail and no clip

#### Scenario: Other size refused
- **WHEN** an archive is asked for a 2048-pixel photo preview
- **THEN** it is refused before any file is read

### Requirement: Variant file types
The variants `s256`, `poster`, `p512`, `p1024` and `p1600` SHALL be stored with the extension `webp` and the content type `image/webp`, and `clip480-5s` and `clip480` with the extension `mp4` and the content type `video/mp4`.

#### Scenario: Clip key
- **WHEN** a video whose SHA-256 starts with `7c01` is archived with the default clip
- **THEN** its clip is at `_thumbs/7c/7c01…/clip480-5s.mp4` in `STANDARD`, with the content type `video/mp4`

## ADDED Requirements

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
