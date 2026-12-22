## ADDED Requirements

### Requirement: The plan names a video that stays
When a photo to delete is shown as a Live Photo and its short video is not deleted with it, because its key has another name or it is also another photo's, the plan SHALL give the video's key and say that it stays in the archive.

#### Scenario: Video stored with a number
- **WHEN** the person plans to delete `data/photos/IMG_1.jpg`, whose short video is stored as `data/photos/IMG_1 (2).mov`
- **THEN** the plan holds the photo alone and says that `data/photos/IMG_1 (2).mov` stays in the archive
