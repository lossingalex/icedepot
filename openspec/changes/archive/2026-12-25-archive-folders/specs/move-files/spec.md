## MODIFIED Requirements

### Requirement: Moving is sorting only
A move SHALL change only the place where IceDepot shows a file: its folder and its name. It SHALL NOT write, copy, rename, restore or delete anything under `data/`, and SHALL NOT touch a local file. The path a file was archived from SHALL stay recorded.

#### Scenario: Folder moved
- **WHEN** the user moves the folder `trips/Samui` into `Family`
- **THEN** its files show under `Family/Samui`, and the objects under `data/` are the same as before

### Requirement: The place shown counts for finding files
Folders, the library's folders, search, the restore basket, downloads and share links SHALL use the place shown and its file name.

#### Scenario: Restore after a move
- **WHEN** `trips/Samui/a.jpg` was moved to `Family/Samui/a.jpg`, then restored and downloaded into a folder
- **THEN** it is saved as `Family/Samui/a.jpg` in that folder

### Requirement: Where files can go
Files and folders SHALL be movable into any folder of the same bucket, also outside the folder at the top they are in, and into a new folder. A folder SHALL also be movable to the top, and one at the top into a folder. Both parts of a Live Photo SHALL move together. A folder that exists already SHALL be used as it is written, whatever the case typed.

#### Scenario: New folder
- **WHEN** the user moves a file into the new folder `2019/Summer` of `Family`
- **THEN** the file shows in `Family/2019/Summer`

#### Scenario: New folder at the top
- **WHEN** the user ticks two files, chooses "All folders" and writes `Best of`
- **THEN** both files show in the new folder `Best of`, beside the others

#### Scenario: Case of a folder
- **WHEN** the folder `Family` exists and the user moves a file into `family`
- **THEN** the file shows in `Family`
