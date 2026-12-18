# Spec Delta

## ADDED Requirements

### Requirement: Long paths on Windows
On Windows, IceDepot SHALL list, read and check files whose full path is 248 characters or more, by opening them with the `\\?\` prefix (`\\?\UNC\` for network paths), whatever the system's long path setting. Paths shown to the user and kept in the catalog SHALL have no prefix.

#### Scenario: Deep folder
- **WHEN** a folder on Windows holds a file whose full path is longer than 260 characters
- **THEN** the scan lists it under its plain path, and hashing reads it

#### Scenario: Short paths and other systems
- **WHEN** a path is shorter than 248 characters, relative, already prefixed, or on macOS or Linux
- **THEN** it is used as it is

### Requirement: Files in use on Windows
When Windows refuses to read a file because another program holds it (a sharing or lock violation), hashing SHALL try again up to 3 times in all, 2 seconds apart. If the file is still in use, it SHALL be reported as in use by another program, with the advice to close that program and archive the folder again, and hashing SHALL go on with the other files. Other read errors SHALL NOT be tried again.

#### Scenario: Busy for a moment
- **WHEN** a file is in use on the first try and free on the second
- **THEN** it is hashed after one wait of 2 seconds

#### Scenario: Kept open
- **WHEN** a file stays in use on all 3 tries
- **THEN** it is reported as in use by another program, and the other files are hashed

#### Scenario: Permission denied
- **WHEN** a file cannot be read for another reason
- **THEN** it is reported with that reason at once, with no wait
