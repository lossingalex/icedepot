## MODIFIED Requirements

### Requirement: Folders command
`icedepot folders` SHALL print the collections of the archive with their number of files and total size. `icedepot folders COLLECTION [PATH]` SHALL print that folder's subfolders and then its files, with sizes and dates, reading only the local catalog. A folder with no file in it SHALL be marked as empty. An unknown collection or folder SHALL end with a non-zero status and a message.

#### Scenario: Collections
- **WHEN** the user runs `icedepot folders` after archiving the collection `photos-2019`
- **THEN** it prints `photos-2019` with its number of files and total size

#### Scenario: Unknown folder
- **WHEN** the user runs `icedepot folders photos-2019 nowhere`
- **THEN** it prints that there is no such folder and exits with a non-zero status
