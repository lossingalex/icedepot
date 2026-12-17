## ADDED Requirements

### Requirement: Preview options on archive
`icedepot archive FOLDER` SHALL make photo previews and video clips by default. `--no-previews` SHALL turn off photo previews and `--no-clips` SHALL turn off video clips for that archive, including its cost estimate.

#### Scenario: No clips
- **WHEN** the user runs `icedepot archive FOLDER --no-clips --yes` on a folder with a video
- **THEN** the video gets its poster and grid thumbnail and no clip

### Requirement: Previews in the archive output
The printed cost estimate SHALL say how many previews it includes when there are any. The summary of `icedepot archive FOLDER` SHALL give the number of previews made and list every archived photo or video that got no preview for a reason not already given for its thumbnail, with the reason. A preview not made SHALL NOT change the exit status.

#### Scenario: Estimate with previews
- **WHEN** a dry run plans one JPEG and one MP4 with previews and clips on
- **THEN** the estimate says it includes 2 previews

#### Scenario: Summary
- **WHEN** a JPEG and an MP4 are archived on Linux with ffmpeg installed
- **THEN** the summary says 2 previews were made

### Requirement: Preview command
`icedepot preview KEY` SHALL find the archived file at that bucket key in the catalog, fetch its largest preview (the clip for a video, the photo preview for a photo, else the poster or grid thumbnail) from the local cache or the bucket, and print where the local copy is. It SHALL never request a restore.

#### Scenario: Video clip
- **WHEN** the user runs `icedepot preview "data/trips/a.mp4"` for a video archived with a clip
- **THEN** the clip is saved in the local preview cache and the command prints its path

#### Scenario: Not archived
- **WHEN** the key is not in the catalog
- **THEN** the command exits with a non-zero status and a message

### Requirement: Preview output file
`icedepot preview KEY --output FILE` SHALL also copy the preview to a new file and SHALL never replace an existing file.

#### Scenario: Output file exists
- **WHEN** the user gives `--output` a file that already exists
- **THEN** the command exits with a non-zero status and the file is unchanged
