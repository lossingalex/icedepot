## ADDED Requirements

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
