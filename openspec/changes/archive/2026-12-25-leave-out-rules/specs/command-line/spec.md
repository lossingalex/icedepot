## ADDED Requirements

### Requirement: Files to leave out on the command line
`icedepot settings` SHALL change the files left out of the archive (specs/leave-out-rules). `--leave-out NAME` and `--leave-out-type TYPE` SHALL add a rule, `--keep NAME` and `--keep-type TYPE` SHALL take one back, all four repeatable, and `--smaller-than SIZE` and `--larger-than SIZE` SHALL set a size, or none with `none`. A value that cannot be used SHALL be refused with status 1 and change nothing.

#### Scenario: Leave out a name
- **WHEN** the user runs `icedepot settings --leave-out '*.bak' --larger-than 4GB`
- **THEN** the command prints both rules, and they count from now on, also for the web app that is already running

#### Scenario: Take back a rule that is not there
- **WHEN** the user runs `icedepot settings --keep '*.old'` and that name is not left out
- **THEN** the command says so, exits with status 1, and changes nothing

## MODIFIED Requirements

### Requirement: Scan command
`icedepot scan FOLDER` SHALL scan the folder read-only and print the number and total size of files to archive, then the ignored, left out (with the rule), skipped (links, Google pointer files, library bundles), cloud-only and unreadable entries. `--ignore PATTERN` (repeatable) SHALL leave out more names, on top of the rules in the settings. The command SHALL make no AWS call. Without `--hash`, it SHALL NOT read file contents, so cloud-only files are not downloaded.

#### Scenario: List only
- **WHEN** the user runs `icedepot scan ~/Pictures/2019`
- **THEN** it prints the file count and total size, and no file content is read

#### Scenario: Missing folder
- **WHEN** the user runs `icedepot scan` on a path that does not exist
- **THEN** it exits with a non-zero status and a message that names the path

### Requirement: Archive options
`--collection NAME` SHALL set the collection, which defaults to the folder's name. `--ignore PATTERN` (repeatable) SHALL leave out more names, on top of the rules in the settings. An invalid collection name, a missing folder, a settings file that cannot be read when the rules are needed, or a catalog that cannot be used SHALL end the command with a non-zero status and a message, before any file is read.

#### Scenario: Invalid collection
- **WHEN** the user runs `icedepot archive FOLDER --dry-run --collection "a/b"`
- **THEN** it exits with a non-zero status and a message that a collection name cannot hold `/`

### Requirement: Report command
`icedepot report FOLDER` SHALL print the safe-to-delete report from the catalog, with `--collection NAME` and `--ignore PATTERN` as for `archive`, and `--note PATH` to write the note. It SHALL NOT hash files. It SHALL exit with status 0 once the report is printed, and with a non-zero status when the folder, the collection name, the settings or the catalog cannot be used, or the note cannot be written.

#### Scenario: Report after an archive
- **WHEN** the user runs `icedepot report ~/Pictures/2019 --offline` after archiving that folder
- **THEN** it says the whole folder is safe to delete and exits with status 0, without reading file contents or calling AWS

#### Scenario: No catalog yet
- **WHEN** the user runs `icedepot report FOLDER --offline` with no catalog
- **THEN** every file is listed as not archived, no catalog file is created, and the command exits with status 0

### Requirement: Settings command
`icedepot settings` SHALL print how much room the saved previews take, their limit and their folder, and the files left out of the archive. `--preview-limit GB` SHALL save a new limit, a whole number from 1 to 1,000, and make room at once when the saved previews take more. Another value SHALL be refused with status 1 and change nothing. The command SHALL make no AWS call.

#### Scenario: Change the limit
- **WHEN** the user runs `icedepot settings --preview-limit 10`
- **THEN** the limit is 10 GB from now on, also for the web app that is already running

#### Scenario: Refused limit
- **WHEN** the user runs `icedepot settings --preview-limit 0`
- **THEN** the command names the range, exits with status 1, and the limit is unchanged
