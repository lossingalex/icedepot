## MODIFIED Requirements

### Requirement: Archive command
`icedepot archive FOLDER` without `--dry-run` SHALL scan, hash and print the plan as the dry run does, then archive it with one line per file. It SHALL print a summary (files and bytes uploaded and verified, aliases recorded, files already archived, every file not archived with the reason), then the safe-to-delete report for the folder, and end with a line saying local files were not changed. It SHALL exit with a non-zero status when any file was not archived.

#### Scenario: First archive
- **WHEN** the user runs `icedepot archive ~/Pictures/2019` while signed in, with a healthy bucket, and confirms
- **THEN** the files are uploaded and verified, the summary gives their number and size, the report says the whole folder is safe to delete, and the command exits with status 0

#### Scenario: Nothing to do
- **WHEN** every file of the folder is already archived
- **THEN** it says there is nothing to upload, asks nothing, prints the safe-to-delete report, and exits with status 0

#### Scenario: Stopped with Ctrl+C
- **WHEN** the user presses Ctrl+C during the uploads
- **THEN** the summary covers the files done so far, says to run the same command again to carry on, and the command exits with status 130

#### Scenario: Some files fail
- **WHEN** one file changes during the archive
- **THEN** the other files are archived, the summary lists that file as changed since hashing and left in place, the report lists it as not safe, and the command exits with a non-zero status

## ADDED Requirements

### Requirement: Note option on archive
`icedepot archive FOLDER --note PATH` SHALL check `PATH` before reading any file, then write the "where did my files go" note there after the report, as a new file only. When the note cannot be written, the command SHALL say why and exit with a non-zero status. `--note` SHALL NOT be accepted with `--dry-run`.

#### Scenario: Archive with a note
- **WHEN** the user runs `icedepot archive FOLDER --yes --note where.txt` and every file is archived
- **THEN** `where.txt` is created with the safe files and the command exits with status 0

#### Scenario: Note with a dry run
- **WHEN** the user runs `icedepot archive FOLDER --dry-run --note where.txt`
- **THEN** it exits with a non-zero status, reads no file and writes no note

### Requirement: Report failure after the uploads
When the safe-to-delete report cannot be made after the uploads (for example the folder is gone), `icedepot archive` SHALL say so, still print the summary and the line about local files, and exit with a non-zero status.

#### Scenario: Folder gone before the report
- **WHEN** the folder cannot be listed again after the uploads
- **THEN** the summary is printed, the command says the report could not be made and to run `icedepot report` later, and exits with a non-zero status

### Requirement: Report command
`icedepot report FOLDER` SHALL print the safe-to-delete report from the catalog alone, with `--collection NAME` and `--ignore PATTERN` as for `archive`, and `--note PATH` to write the note. It SHALL NOT hash files, sign in, make any network call, or create or change the catalog. It SHALL exit with status 0 once the report is printed, and with a non-zero status when the folder, the collection name or the catalog cannot be used, or the note cannot be written.

#### Scenario: Report after an archive
- **WHEN** the user runs `icedepot report ~/Pictures/2019` after archiving that folder
- **THEN** it says the whole folder is safe to delete and exits with status 0, without reading file contents or calling AWS

#### Scenario: No catalog yet
- **WHEN** the user runs `icedepot report FOLDER` with no catalog
- **THEN** every file is listed as not archived, no catalog file is created, and the command exits with status 0
