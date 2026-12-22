## MODIFIED Requirements

### Requirement: A Live Photo goes with its video
When a file to delete is the photo of a Live Photo, the plan SHALL also hold its short video, as a file of its own that names the photo, with its size, charge, thumbnails and previews, but only when the keys of the two are the same before the extension. The video SHALL be deleted after the photo. When another archived photo that is not being deleted is paired with the same video, the video SHALL stay. Deleting only the video SHALL NOT delete the photo.

#### Scenario: Live Photo deleted
- **WHEN** the person plans to delete `IMG_0001.HEIC`, archived with its 3-second `IMG_0001.MOV`
- **THEN** the plan lists both files and says the video is deleted with the Live Photo

#### Scenario: Video shared with a RAW file
- **WHEN** `IMG_0001.JPG`, `IMG_0001.DNG` and `IMG_0001.MOV` are archived and only the JPG is to be deleted
- **THEN** the plan holds the JPG alone

#### Scenario: Video cannot be deleted
- **WHEN** the photo was deleted and the bucket refuses to delete the video
- **THEN** the person is told that the photo was deleted and the video is still archived

#### Scenario: Unrelated file recorded as the video
- **WHEN** the catalog records `data/family/party.mov` at the path `photos/IMG_0001.MOV`, next to `data/photos/IMG_0001.HEIC`, and the person deletes the photo
- **THEN** the plan holds the photo alone, and `party.mov` keeps every version

## ADDED Requirements

### Requirement: The plan points out a key under another name
When the key of a file to delete is not the one its recorded path gives, apart from a number the archive added, the plan SHALL give the key and ask the person to check that it is the file they mean.

#### Scenario: Key and path differ
- **WHEN** the file recorded at `photos/IMG_0001.MOV` has the key `data/family/party.mov`
- **THEN** the plan says that the bucket holds it as `data/family/party.mov`
