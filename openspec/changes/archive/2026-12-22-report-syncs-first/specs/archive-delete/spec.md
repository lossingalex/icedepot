## ADDED Requirements

### Requirement: The plan uses a synced catalog
Before making the plan, `icedepot delete` SHALL sync the catalog with the bucket, as `icedepot archive` does. When the sync fails or is left for later, it SHALL say so and when the catalog last matched the bucket, and go on. The delete page SHALL say when the catalog last matched the bucket and that Sync now on the home page brings in changes made on other computers.

#### Scenario: Path recorded on another computer
- **WHEN** another computer recorded a second path for the content of `data/photos/a.jpg` and saved its catalog, and the person runs `icedepot delete data/photos/a.jpg`
- **THEN** the plan lists that second path

#### Scenario: Sync fails
- **WHEN** the sync before the plan fails
- **THEN** IceDepot says the catalog was not synced and when it last matched the bucket, then shows the plan

### Requirement: A Live Photo goes with its video
When a file to delete is the photo of a Live Photo, the plan SHALL also hold its short video, as a file of its own that names the photo, with its size, charge, thumbnails and previews. The video SHALL be deleted after the photo. When another archived photo that is not being deleted is paired with the same video, the video SHALL stay. Deleting only the video SHALL NOT delete the photo.

#### Scenario: Live Photo deleted
- **WHEN** the person plans to delete `IMG_0001.HEIC`, archived with its 3-second `IMG_0001.MOV`
- **THEN** the plan lists both files and says the video is deleted with the Live Photo

#### Scenario: Video shared with a RAW file
- **WHEN** `IMG_0001.JPG`, `IMG_0001.DNG` and `IMG_0001.MOV` are archived and only the JPG is to be deleted
- **THEN** the plan holds the JPG alone

#### Scenario: Video cannot be deleted
- **WHEN** the photo was deleted and the bucket refuses to delete the video
- **THEN** the person is told that the photo was deleted and the video is still archived
