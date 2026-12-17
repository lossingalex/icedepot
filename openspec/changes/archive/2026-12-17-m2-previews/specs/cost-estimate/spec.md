## ADDED Requirements

### Requirement: Previews in the estimate
For each file to upload, the estimate SHALL also count, by its extension and the archive's preview choices, the previews it will get: with photo previews on, a photo one S3 Standard upload of up to 400 KB; with video clips on, a video one upload of up to 3 MB. Their uploads SHALL be at the S3 Standard PUT rate and their bytes in the storage per month at the S3 Standard rate, like thumbnails, and left out of the 180-day minimum.

#### Scenario: Previews on
- **WHEN** a plan uploads 2 JPEG photos and one MP4 video with previews and clips on
- **THEN** the estimate counts 3 preview uploads and 3.8 MB of previews, besides the thumbnails

#### Scenario: Previews off
- **WHEN** the same plan is estimated with previews and clips off
- **THEN** the estimate counts no preview
