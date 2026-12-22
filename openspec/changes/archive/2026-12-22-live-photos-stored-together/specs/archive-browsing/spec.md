## MODIFIED Requirements

### Requirement: Live Photos shown as one item
A verified photo and a verified video of the same bucket and collection, in the same folder and with the same name before the extension, the video 5 seconds long or shorter, SHALL be shown as one Live Photo when their keys also have the same folder and the same name before the extension, apart from a number the archive added. A video longer than 5 seconds, or whose length is not recorded, SHALL be shown on its own.

#### Scenario: Live Photo in a folder
- **WHEN** a folder holds `IMG_0001.HEIC` and the 3-second video `IMG_0001.MOV`
- **THEN** the grid shows one tile for `IMG_0001.HEIC` with a "Live" mark, and no tile for the video

#### Scenario: Long video with the same name
- **WHEN** a folder holds `IMG_0002.JPG` and the 40-second video `IMG_0002.MOV`
- **THEN** the grid shows both tiles

#### Scenario: Stored somewhere else
- **WHEN** a photo and a short video are recorded at the same path before the extension, but the video's key is in another folder
- **THEN** the grid shows both tiles
