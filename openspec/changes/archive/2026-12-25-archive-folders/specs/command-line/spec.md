## ADDED Requirements

### Requirement: Folder options
`--folder PATH` SHALL set the folder of the archive for `archive` and `report`, with the name of the chosen folder added unless `--no-keep-name` is given (specs/archive-folders). `--collection PATH`, from earlier versions, SHALL mean exactly that folder, and SHALL be refused together with `--folder`.

#### Scenario: Folder and name
- **WHEN** the user runs `icedepot archive ~/Pictures/2016 --folder photo --dry-run`
- **THEN** it says the files go to `photo/2016`, and with `--no-keep-name` to `photo`

#### Scenario: A script from before
- **WHEN** a script runs `icedepot archive ~/Pictures/2016 --collection Trips`
- **THEN** the files go to `Trips`, as before

#### Scenario: Archived before
- **WHEN** `~/Pictures/2016` was archived to `photo/2016` and the user runs `icedepot archive ~/Pictures/2016`
- **THEN** its new files go to `photo/2016`, and the command says so

## MODIFIED Requirements

### Requirement: Archive options
`--folder PATH` SHALL set the folder of the archive ("Folder options"). `--ignore PATTERN` (repeatable) SHALL leave out more names, on top of the rules in the settings. A path that cannot be a folder of the archive, a missing folder, a settings file that cannot be read when the rules are needed, or a catalog that cannot be used SHALL end the command with a non-zero status and a message, before any file is read.

#### Scenario: Invalid collection
- **WHEN** the user runs `icedepot archive FOLDER --dry-run --folder "a/../b"`
- **THEN** it exits with a non-zero status and a message that says why

### Requirement: Report command
`icedepot report FOLDER` SHALL print the safe-to-delete report from the catalog, with `--folder PATH`, `--no-keep-name` and `--ignore PATTERN` as for `archive`, and `--note PATH` to write the note. It SHALL NOT hash files. It SHALL exit with status 0 once the report is printed, and with a non-zero status when the folder, the folder of the archive, the settings or the catalog cannot be used, or the note cannot be written.

#### Scenario: Report after an archive
- **WHEN** the user runs `icedepot report ~/Pictures/2019 --offline` after archiving that folder
- **THEN** it says the whole folder is safe to delete and exits with status 0, without reading file contents or calling AWS

#### Scenario: No catalog yet
- **WHEN** the user runs `icedepot report FOLDER --offline` with no catalog
- **THEN** every file is listed as not archived, no catalog file is created, and the command exits with status 0

### Requirement: Folders command
`icedepot folders` SHALL print the folders at the top of the archive with their number of files and total size. `icedepot folders FOLDER [PATH]` SHALL take a path such as `photo/mobile` too, and SHALL print that folder's subfolders and then its files, with sizes and dates, reading only the local catalog. A folder with no file in it SHALL be marked as empty. An unknown folder SHALL end with a non-zero status and a message.

#### Scenario: Collections
- **WHEN** the user runs `icedepot folders` after archiving the folder `photos-2019`
- **THEN** it prints `photos-2019` with its number of files and total size

#### Scenario: Unknown folder
- **WHEN** the user runs `icedepot folders photos-2019 nowhere`
- **THEN** it prints that there is no such folder and exits with a non-zero status

### Requirement: Timeline command
`icedepot timeline` SHALL print the months that have archived files, newest first, with their number of files. `icedepot timeline YYYY-MM` SHALL print that month's files, oldest first. A month written another way SHALL end with a non-zero status and a message.

#### Scenario: One month
- **WHEN** the user runs `icedepot timeline 2019-07`
- **THEN** it prints the files dated July 2019 with their folder, path, size and date

### Requirement: Archive chosen files
`icedepot archive` SHALL take one folder, or one or more files of the same folder. For files, the name of the chosen folder SHALL be the name of the folder they are in, and each file SHALL get the key it has when the whole folder is archived. `--chunked` with files SHALL be refused.

#### Scenario: Files, then their folder
- **WHEN** the user archives `2019/a.jpg`, then the folder `2019`
- **THEN** `a.jpg` is stored as `data/2019/a.jpg` and the second run finds it already archived
