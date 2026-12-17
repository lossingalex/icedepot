## ADDED Requirements

### Requirement: Folders command
`icedepot folders` SHALL print the collections of the archive with their number of files and total size. `icedepot folders COLLECTION [PATH]` SHALL print that folder's subfolders and then its files, with sizes and dates, reading only the local catalog. An unknown collection or folder SHALL end with a non-zero status and a message.

#### Scenario: Collections
- **WHEN** the user runs `icedepot folders` after archiving the collection `photos-2019`
- **THEN** it prints `photos-2019` with its number of files and total size

#### Scenario: Unknown folder
- **WHEN** the user runs `icedepot folders photos-2019 nowhere`
- **THEN** it prints that no archived file is in that folder and exits with a non-zero status

### Requirement: Timeline command
`icedepot timeline` SHALL print the months that have archived files, newest first, with their number of files. `icedepot timeline YYYY-MM` SHALL print that month's files, oldest first. A month written another way SHALL end with a non-zero status and a message.

#### Scenario: One month
- **WHEN** the user runs `icedepot timeline 2019-07`
- **THEN** it prints the files dated July 2019 with their collection, path, size and date
