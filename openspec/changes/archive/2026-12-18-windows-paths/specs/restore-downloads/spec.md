# Spec Delta

## MODIFIED Requirements

### Requirement: Safe download paths
A basket item whose collection or path has a part that is empty, `.` or `..`, or contains a NUL, or (outside Windows) a backslash, SHALL NOT be downloaded; it SHALL be recorded as failed with the reason. On Windows, a backslash is one of the characters replaced by the Windows name rules. No download SHALL write outside the chosen folder.

#### Scenario: Path that climbs out
- **WHEN** an item's path is `../outside.jpg`
- **THEN** nothing is written and the item is recorded as failed with an unsafe path

#### Scenario: Backslash
- **WHEN** an item's path is `a\..\b.jpg`
- **THEN** it is refused on macOS and Linux, and restored as `a_.._b.jpg` on Windows

## ADDED Requirements

### Requirement: Windows names at restore
On Windows, each folder and file name of a restored item SHALL be made valid for Windows: each of `< > : " / \ | ? *` and each control character SHALL become `_`; trailing dots and spaces SHALL become `_`; a device name (`CON`, `PRN`, `AUX`, `NUL`, `COM0` to `COM9`, `LPT0` to `LPT9`, `CONIN$`, `CONOUT$`), with or without an extension, SHALL get `_` after its base. The key in the archive SHALL keep the original name, and other systems SHALL keep names as they are.

#### Scenario: Name with a colon
- **WHEN** `notes: june.txt` is restored on Windows
- **THEN** it is written as `notes_ june.txt`, verified, and listed as renamed

#### Scenario: Device name
- **WHEN** `CON.jpg` is restored on Windows
- **THEN** it is written as `CON_.jpg`

#### Scenario: Same name on macOS
- **WHEN** `who?.jpg` is restored on macOS
- **THEN** it keeps its name and is not listed as renamed

### Requirement: Renamed files are listed
Files restored under a new name SHALL be listed after the download, in the terminal and on the basket page, with the key and the local path.

#### Scenario: List after a download
- **WHEN** a download on Windows renames one file
- **THEN** the result says one file got a new name and shows its key and local path

### Requirement: Long paths at restore on Windows
On Windows, a download SHALL create folders and write files whose full path is 248 characters or more through the `\\?\` prefix. Download records and the result SHALL keep the plain path.

#### Scenario: Deep restore
- **WHEN** a restored file's path in the chosen folder is longer than 260 characters on Windows
- **THEN** it is written and verified, and its record holds the plain path
