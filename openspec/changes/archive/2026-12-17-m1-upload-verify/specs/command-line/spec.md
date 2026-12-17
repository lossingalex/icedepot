# Spec Delta

## ADDED Requirements

### Requirement: Archive command
`icedepot archive FOLDER` without `--dry-run` SHALL scan, hash and print the plan as the dry run does, then archive it with one line per file. It SHALL print a summary (files and bytes uploaded and verified, aliases recorded, files already archived, every file not archived with the reason) and end with a line saying local files were not changed. It SHALL exit with a non-zero status when any file was not archived.

#### Scenario: First archive
- **WHEN** the user runs `icedepot archive ~/Pictures/2019` while signed in, with a healthy bucket, and confirms
- **THEN** the files are uploaded and verified, the summary gives their number and size, and the command exits with status 0

#### Scenario: Nothing to do
- **WHEN** every file of the folder is already archived
- **THEN** it says there is nothing to upload, asks nothing, and exits with status 0

#### Scenario: Stopped with Ctrl+C
- **WHEN** the user presses Ctrl+C during the uploads
- **THEN** the summary covers the files done so far, says to run the same command again to carry on, and the command exits with status 130

#### Scenario: Some files fail
- **WHEN** one file changes during the archive
- **THEN** the other files are archived, the summary lists that file as changed since hashing and left in place, and the command exits with a non-zero status

### Requirement: Archive checks before reading files
Before reading any file, `icedepot archive FOLDER` without `--dry-run` SHALL stop with a non-zero status and a message when the user is not signed in through the IceDepot role, or when the bucket health check finds a problem.

#### Scenario: Not signed in
- **WHEN** the user runs `icedepot archive FOLDER` without an AWS sign-in
- **THEN** it exits with a non-zero status, says how to sign in, and reads no file

#### Scenario: Bucket problem
- **WHEN** the bucket health check reports a problem, such as public access not blocked
- **THEN** it exits with a non-zero status, names the problem, and reads no file

### Requirement: Archive confirmation
Before uploading, `icedepot archive FOLDER` SHALL ask the user to confirm, naming the number and size of files to upload and the bucket, and reminding that Deep Archive bills each file for at least 180 days. `--yes` SHALL skip the question. Without a yes, nothing SHALL be uploaded or written to the catalog.

#### Scenario: User says no
- **WHEN** the user answers no
- **THEN** nothing is uploaded, the catalog is unchanged, and the command exits with a non-zero status

#### Scenario: Unattended run
- **WHEN** the user runs `icedepot archive FOLDER --yes`
- **THEN** it uploads without asking

## REMOVED Requirements

### Requirement: Uploading is not available yet
**Reason**: Uploading is built by this change.
**Migration**: `icedepot archive FOLDER` now archives the folder after a confirmation; use `--dry-run` to only see the plan.
