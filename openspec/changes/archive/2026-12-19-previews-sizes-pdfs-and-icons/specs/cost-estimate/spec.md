## MODIFIED Requirements

### Requirement: Thumbnails in the estimate
For each file to upload, the estimate SHALL count by its extension, as the archive does, the thumbnails it will get: a photo or a PDF one S3 Standard upload of up to 50 KB, a video two uploads of up to 200 KB in all. Files of other kinds SHALL add no thumbnail.

#### Scenario: Photos and a video
- **WHEN** a plan uploads 2 JPEG photos, one MP4 video and one PDF
- **THEN** the estimate counts 5 thumbnail uploads and 350 KB of thumbnails

### Requirement: Previews in the estimate
For each file to upload, the estimate SHALL also count, by extension and preview choices, its previews: with photo previews on, a photo or PDF one S3 Standard upload of up to 100 KB at 512 pixels or 250 KB at 1024 pixels; with video clips on, a video one upload of up to 1.5 MB for a 5-second clip or 3 MB for a 10-second clip. Like thumbnails, they SHALL be counted at the S3 Standard rates and left out of the 180-day minimum. The estimate SHALL name the sizes it counts.

#### Scenario: Previews on
- **WHEN** a plan uploads 2 JPEG photos and one MP4 video with previews and clips on and the default choices
- **THEN** the estimate counts 3 preview uploads and 1.7 MB of previews (2 × 100 KB and 1.5 MB), besides the thumbnails, and names 512 px photos and 5-second clips

#### Scenario: Larger previews
- **WHEN** the same plan is estimated with 1024-pixel previews and 10-second clips
- **THEN** the estimate counts 3 preview uploads and 3.5 MB of previews (2 × 250 KB and 3 MB)

#### Scenario: Previews off
- **WHEN** the same plan is estimated with previews and clips off
- **THEN** the estimate counts no preview
