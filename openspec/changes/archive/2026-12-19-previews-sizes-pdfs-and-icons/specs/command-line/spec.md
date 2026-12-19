## MODIFIED Requirements

### Requirement: Preview options on archive
`icedepot archive FOLDER` SHALL make photo previews and video clips by default, at 512 pixels and 5 seconds. `--preview-size 1024` SHALL make 1024-pixel photo previews and `--clip-length 10` 10-second clips instead; any other value SHALL be refused before the folder is read. `--no-previews` SHALL turn off photo previews and `--no-clips` SHALL turn off video clips for that archive, including its cost estimate.

#### Scenario: No clips
- **WHEN** the user runs `icedepot archive FOLDER --no-clips --yes` on a folder with a video
- **THEN** the video gets its poster and grid thumbnail and no clip

#### Scenario: Larger previews
- **WHEN** the user runs `icedepot archive FOLDER --preview-size 1024 --clip-length 10 --yes` on a folder with a photo and a video
- **THEN** the photo gets `p1024` and the video `clip480`, and the estimate names 1024 px photos and 10-second clips

#### Scenario: Size not offered
- **WHEN** the user runs `icedepot archive FOLDER --preview-size 1600`
- **THEN** the command exits with a usage error and reads nothing

### Requirement: Previews in the archive output
The printed cost estimate SHALL say how many previews it includes when there are any, and of which sizes. The summary of `icedepot archive FOLDER` SHALL give the number of previews made and list every archived photo, video or PDF that got no preview for a reason not already given for its thumbnail, with the reason. A preview not made SHALL NOT change the exit status.

#### Scenario: Estimate with previews
- **WHEN** a dry run plans one JPEG and one MP4 with previews and clips on
- **THEN** the estimate says it includes 2 previews (512 px photos, 5-second video clips)

#### Scenario: Summary
- **WHEN** a JPEG and an MP4 are archived on Linux with ffmpeg installed
- **THEN** the summary says 2 previews were made
