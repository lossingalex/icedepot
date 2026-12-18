# Spec Delta

## ADDED Requirements

### Requirement: Live Photos shown as one item
A verified photo and a verified video of the same bucket and collection, in the same folder and with the same name before the extension, the video 5 seconds long or shorter, SHALL be shown as one Live Photo. A video longer than 5 seconds, or whose length is not recorded, SHALL be shown on its own.

#### Scenario: Live Photo in a folder
- **WHEN** a folder holds `IMG_0001.HEIC` and the 3-second video `IMG_0001.MOV`
- **THEN** the grid shows one tile for `IMG_0001.HEIC` with a "Live" mark, and no tile for the video

#### Scenario: Long video with the same name
- **WHEN** a folder holds `IMG_0002.JPG` and the 40-second video `IMG_0002.MOV`
- **THEN** the grid shows both tiles

### Requirement: Live Photo in the grid and lightbox
The folder view, the timeline and the gallery SHALL leave a Live Photo's video out of the grid and show its photo with a "Live" mark. With JavaScript on, the lightbox SHALL show the photo's still with the video's clip ready to play from it.

#### Scenario: Lightbox
- **WHEN** the user opens a Live Photo tile whose video has a stored clip
- **THEN** the dialog shows the still with the clip `/previews/<SHA-256 of the video>/clip480` ready to play
