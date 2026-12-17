## ADDED Requirements

### Requirement: Scan command
`icedepot scan FOLDER` SHALL scan the folder read-only and print the number and total size of files to archive, then the ignored, skipped (links, Google pointer files, library bundles), cloud-only and unreadable entries. `--ignore PATTERN` (repeatable) SHALL add ignore patterns. The command SHALL make no AWS call. Without `--hash`, it SHALL NOT read file contents, so cloud-only files are not downloaded.

#### Scenario: List only
- **WHEN** the user runs `icedepot scan ~/Pictures/2019`
- **THEN** it prints the file count and total size, and no file content is read

#### Scenario: Missing folder
- **WHEN** the user runs `icedepot scan` on a path that does not exist
- **THEN** it exits with a non-zero status and a message that names the path

### Requirement: Scan with hashing
`icedepot scan FOLDER --hash` SHALL also hash the files and print the files changed while reading, the files that could not be read, and the groups of duplicates. It SHALL exit with a non-zero status, before reading any file, when there is not enough free space to read the cloud-only files.

#### Scenario: Hash and duplicates
- **WHEN** the user runs `icedepot scan FOLDER --hash` on a folder with two identical files
- **THEN** it prints that group of duplicates and exits with status 0

#### Scenario: Not enough space
- **WHEN** the cloud-only files do not fit in the free space
- **THEN** it exits with a non-zero status and prints the space needed and free
