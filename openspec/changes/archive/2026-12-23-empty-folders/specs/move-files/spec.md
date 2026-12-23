## ADDED Requirements

### Requirement: Empty folders
The user SHALL be able to make a folder with no file in it, at the top or in any folder; a name with `/` SHALL make each folder of the path that is missing. Files and folders SHALL be movable into it, and it SHALL be movable, as any folder. A folder the user made SHALL stay when its last file leaves it. Making, moving or removing one SHALL NOT write anything under `data/` or on the computer.

#### Scenario: Made, then filled
- **WHEN** the user makes the folder `Family/2026` and moves `phone/IMG_1.jpg` into it
- **THEN** the file shows in `Family/2026`

#### Scenario: Last file leaves
- **WHEN** the user made `Best of`, moved a file into it and moves the file away again
- **THEN** `Best of` is still shown, as an empty folder

### Requirement: Folders that cannot be made
Making a folder SHALL be refused, and change nothing, when no name is given, when the folder is there already, whatever the case typed, when a file there has its name, when its path is longer than 1,024 bytes, or when the name is not usable for a new folder of a move. The user SHALL be told why, and SHALL keep the name typed.

#### Scenario: There already
- **WHEN** `trips/Samui` exists and the user makes `samui` in `trips`
- **THEN** nothing is made, and the message says that there is already a folder with that name

### Requirement: Removing an empty folder
The user SHALL be able to remove a folder they made while no file is in it at any depth, with the empty folders in it, without the admin role. A folder that holds a file SHALL be refused.

#### Scenario: A file came in
- **WHEN** the page of the empty folder `Family` is open, a file is moved into it elsewhere, and the user presses "Remove this folder"
- **THEN** nothing is removed, and the message says that there are files in the folder

### Requirement: Empty folders are recorded
Making, moving or removing an empty folder SHALL write a move record before the catalog changes, under the rules of a move record. A rebuild, a merge and a sync SHALL show the folders the user made and did not remove, by the last record that names each. A record that names folders SHALL have version 2, and any other version 1, so that an IceDepot from before empty folders still follows the moves of files.

#### Scenario: Lost catalog
- **WHEN** the user made `Family`, and the catalog is rebuilt from the bucket
- **THEN** `Family` is shown, as an empty folder

#### Scenario: Other computer
- **WHEN** one computer makes `Family` while the other archives files, and both sync
- **THEN** both show `Family` and the new files

#### Scenario: Two at the same time
- **WHEN** a terminal makes `Best of` while the page is making `Family`
- **THEN** both are shown, on this computer and after a sync

#### Scenario: Computer that was not updated
- **WHEN** a computer with an IceDepot from before empty folders saves its catalog after `Family` was made
- **THEN** the next sync of an updated computer shows `Family` again

### Requirement: New folder on the page
Every folder page SHALL have "New folder", which opens a field for the name and makes the folder in the one shown. The page of a folder without files SHALL have "Remove this folder". After each, the page SHALL say what was done and offer "Undo". Both SHALL work with the keyboard and without JavaScript, and SHALL need the page's own token and a sign-in.

#### Scenario: Made in a folder
- **WHEN** the user opens `trips`, presses "New folder", writes `2026` and presses "Create"
- **THEN** `trips` shows the empty folder `2026`, with "New folder: trips/2026" and "Undo"

#### Scenario: Undone
- **WHEN** the user presses "Undo" after that
- **THEN** `2026` is gone, and the page says so

### Requirement: Folder commands
`icedepot new-folder <folder>` SHALL make an empty folder and `icedepot remove-folder <folder>` SHALL remove one, named as `icedepot folders` shows them, then sync the catalog. Both SHALL say what was done, and exit with 1 and a message when nothing was.

#### Scenario: Made in a terminal
- **WHEN** the user runs `icedepot new-folder Family/2026`
- **THEN** `icedepot folders Family` lists `2026`
