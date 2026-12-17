## MODIFIED Requirements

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

### Requirement: Making thumbnails only reads the file
Making thumbnails and reading media metadata SHALL only read the local file and SHALL make no network call. A system tool that writes its thumbnail to a file SHALL write it only into a private temporary folder that is removed right after. Nothing SHALL be written next to the user's files.

#### Scenario: Folder after the archive
- **WHEN** a folder of photos and videos is archived
- **THEN** the folder holds the same files with the same content and modified times, and nothing else

#### Scenario: Quick Look output
- **WHEN** Quick Look makes the thumbnail of a HEIC photo on macOS
- **THEN** it writes into a new temporary folder outside the photo's folder, and that folder no longer exists once the thumbnail is read
