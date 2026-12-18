# Spec Delta

## ADDED Requirements

### Requirement: Delete from the archive on the command line
`icedepot delete KEY...` SHALL show the delete plan and the early-deletion charge, then ask the person to type `delete`, and delete only on that answer. It SHALL print each deleted key, the number of thumbnails and previews removed, the deletion record and the snapshot saved, and exit with a non-zero status when nothing was deleted or the run stopped part way.

#### Scenario: Confirmed
- **WHEN** the user runs `icedepot delete data/trips/IMG_1.jpg` and types `delete`
- **THEN** the file is deleted and the command prints `Deleted: data/trips/IMG_1.jpg`

#### Scenario: Not confirmed
- **WHEN** the user types anything else
- **THEN** the command prints `Nothing was deleted.` and exits with a non-zero status
