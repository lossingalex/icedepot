## MODIFIED Requirements

### Requirement: Report command
`icedepot report FOLDER` SHALL print the safe-to-delete report from the catalog, with `--collection NAME` and `--ignore PATTERN` as for `archive`, and `--note PATH` to write the note. It SHALL NOT hash files. It SHALL exit with status 0 once the report is printed, and with a non-zero status when the folder, the collection name or the catalog cannot be used, or the note cannot be written.

#### Scenario: Report after an archive
- **WHEN** the user runs `icedepot report ~/Pictures/2019 --offline` after archiving that folder
- **THEN** it says the whole folder is safe to delete and exits with status 0, without reading file contents or calling AWS

#### Scenario: No catalog yet
- **WHEN** the user runs `icedepot report FOLDER --offline` with no catalog
- **THEN** every file is listed as not archived, no catalog file is created, and the command exits with status 0

## ADDED Requirements

### Requirement: Report syncs first
When signed in, `icedepot report` SHALL sync the catalog with the bucket before building the report, as `icedepot archive` does. A failed sync SHALL NOT stop the report. With `--offline` it SHALL NOT sign in or make any network call.

#### Scenario: Deleted on another computer
- **WHEN** a file was deleted from the archive on another computer, and the user runs `icedepot report` on this computer while signed in
- **THEN** the catalog is synced first, and the file's local copy is not listed as safe to delete


### Requirement: Report without a sync says how old the catalog is
When `icedepot report` does not sync (not signed in, offline, `--offline`, the sync failed, or it was left for later), it SHALL say why, when this computer's catalog last matched the bucket (or that it never did), and that a file deleted from the archive since then on another computer may still be listed as safe to delete.

#### Scenario: Not signed in
- **WHEN** the user runs `icedepot report FOLDER` while not signed in
- **THEN** the report is printed from the local catalog, with a line giving the time of the last sync and the warning
