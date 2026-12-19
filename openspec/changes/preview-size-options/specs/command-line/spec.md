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
