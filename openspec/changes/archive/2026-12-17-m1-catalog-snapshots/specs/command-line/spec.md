## ADDED Requirements

### Requirement: Snapshot after an archive
At the end of every `icedepot archive FOLDER` run that wrote to the catalog, IceDepot SHALL save a catalog snapshot and say which one, or that the newest is up to date. A dry run, or a run where the user does not confirm, SHALL NOT save one. A snapshot that cannot be saved SHALL be reported with a hint to run `icedepot snapshot`, and SHALL NOT change the exit status.

#### Scenario: Snapshot saved
- **WHEN** a folder is archived
- **THEN** the output names the snapshot saved under `_catalog/`

#### Scenario: Snapshot refused
- **WHEN** S3 refuses the snapshot upload after a successful archive
- **THEN** the output says the snapshot was not saved and to run `icedepot snapshot`, and the command exits with status 0

### Requirement: Snapshot command
`icedepot snapshot` SHALL save a catalog snapshot now, under the same rules, and exit with 1 when it cannot be saved or the user is not signed in.

#### Scenario: Snapshot on demand
- **WHEN** the user runs `icedepot snapshot` while signed in
- **THEN** a snapshot is saved, or the output says the newest one is up to date

### Requirement: Rebuild command
`icedepot rebuild-catalog` SHALL rebuild the catalog from the bucket, print the base used, the counts and every problem, unrecoverable object and missing object, then replace the local catalog. `--from-manifests` SHALL skip snapshots and `--snapshot KEY` SHALL name the snapshot to start from. It SHALL exit with 1 when the user says no or anything was listed, else 0.

#### Scenario: Rebuild with no local catalog
- **WHEN** the user runs `icedepot rebuild-catalog` and there is no local catalog
- **THEN** the local catalog is created with the rebuilt records without a question

### Requirement: Rebuild keeps the old catalog
When the local catalog holds any record, `icedepot rebuild-catalog` SHALL ask before replacing it (`--yes` skips the question) and SHALL first keep a copy of it as `catalog-before-rebuild-<UTC time>.sqlite` in the same folder.

#### Scenario: Rebuild with a catalog in place
- **WHEN** the user runs `icedepot rebuild-catalog` and answers yes
- **THEN** the local catalog holds the rebuilt records, and a `catalog-before-rebuild-…sqlite` copy of the old one is next to it

#### Scenario: User says no
- **WHEN** the user answers no to the replace question
- **THEN** the local catalog is unchanged, no copy is made, and the command exits with 1
