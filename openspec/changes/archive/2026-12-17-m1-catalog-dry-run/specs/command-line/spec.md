# Spec Delta

## ADDED Requirements

### Requirement: Archive dry run
`icedepot archive FOLDER --dry-run` SHALL scan and hash the folder as `scan --hash` does, build the archive plan against the catalog, and print the plan's totals, the renamed files with their new keys and the files whose keys are too long. It SHALL end with a line saying nothing was uploaded or changed. It SHALL make no AWS call and SHALL NOT create or change the catalog.

#### Scenario: First dry run
- **WHEN** the user runs `icedepot archive ~/Pictures/2019 --dry-run` with no catalog yet
- **THEN** it prints the number and size of files to upload, says nothing was uploaded or changed, exits with status 0, and no catalog file is created

#### Scenario: Not enough space
- **WHEN** the cloud-only files do not fit in the free space
- **THEN** it exits with a non-zero status before reading any file, and prints the space needed and free

### Requirement: Archive options
`--collection NAME` SHALL set the collection, which defaults to the folder's name. `--ignore PATTERN` (repeatable) SHALL add ignore patterns. An invalid collection name, a missing folder or a catalog that cannot be used SHALL end the command with a non-zero status and a message, before any file is read.

#### Scenario: Invalid collection
- **WHEN** the user runs `icedepot archive FOLDER --dry-run --collection "a/b"`
- **THEN** it exits with a non-zero status and a message that a collection name cannot hold `/`

### Requirement: Uploading is not available yet
Until uploading is built, `icedepot archive FOLDER` without `--dry-run` SHALL exit with a non-zero status and a message to use `--dry-run`, without reading any file.

#### Scenario: Archive without dry run
- **WHEN** the user runs `icedepot archive FOLDER`
- **THEN** it exits with a non-zero status and says uploading is not built yet and to use `--dry-run`
