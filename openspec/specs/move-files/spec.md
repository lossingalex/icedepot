# move-files Specification

## Purpose

Lets the user sort archived files and folders into other folders in IceDepot, without touching the files in Deep Archive or on the computer, and keeps that sorting safe in the bucket.

## Requirements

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

### Requirement: The archived path counts for local files
The archive plan, the safe-to-delete report, the audit and the delete of a file by its key SHALL use the path a file was archived from. The delete of a folder or of chosen files SHALL use the place shown (specs/archive-delete).

#### Scenario: Archived again after a move
- **WHEN** the files of the folder `trips` were moved elsewhere and the user archives `trips` again unchanged
- **THEN** nothing is uploaded, and the report lists the local files as safe to delete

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

### Requirement: Moves that are refused
A move SHALL be refused, and change nothing, when it puts a folder into itself, a file outside every folder, or files at a path longer than 1,024 bytes, when a new folder's name is only dots or holds a backslash, a control or an invisible character, when a file there has the name of the folder, or when a file is no longer what the user chose. The user SHALL be told why.

#### Scenario: Into itself
- **WHEN** the user moves `trips/Samui` into `trips/Samui/beach`
- **THEN** nothing is moved, and the message says to choose a folder outside it

### Requirement: Taken names get a number
When a name is taken in the new folder, whatever its case, the file moved SHALL get the next free number, such as `IMG_1 (2).jpg`, and the file there SHALL stay as it is. Files moved together that share the name before the extension SHALL get the same number. The user SHALL be told how many files got one.

#### Scenario: Same name
- **WHEN** `phone/IMG_1.jpg` is moved into a folder that shows another `IMG_1.jpg`
- **THEN** it shows there as `IMG_1 (2).jpg`

### Requirement: Move record
Before a move changes the catalog, IceDepot SHALL write one record `_moves/<UTC time>-<6 hex>.jsonl.gz` in `STANDARD`, with `If-None-Match: *`, naming the key and the new place of each file. When S3 does not have it, nothing SHALL be moved. When S3 has it although its answer was lost, the move SHALL go on. When the catalog cannot be changed after it, the user SHALL be told that the move is recorded and that the next sync shows it. A move SHALL NOT need the archive lock.

#### Scenario: Record refused
- **WHEN** S3 refuses the record
- **THEN** every file stays where it was shown, and the message says so

#### Scenario: Nobody can tell
- **WHEN** the connection is lost while the record is sent, and S3 cannot be asked whether it has it
- **THEN** nothing is moved, and the message says that the next sync can still show the files in their new place

#### Scenario: Moved during an upload
- **WHEN** the user moves a folder while an upload runs
- **THEN** the folder is moved at once, and the upload goes on

### Requirement: Records come back
A catalog rebuild and a merge of two computers SHALL show each file at its place in the last record that names it, in the order S3 received the records. A file archived again under its key after that record SHALL show where it was archived. A record that cannot be read, or that names an unusable path, SHALL be reported and skipped. `icedepot rebuild-catalog` SHALL print how many files show where they were moved.

#### Scenario: Lost catalog
- **WHEN** a folder was moved, and the catalog is rebuilt from the run lists alone
- **THEN** its files show where they were moved

#### Scenario: Both computers changed
- **WHEN** one computer moved a folder while the other archived files, and both sync
- **THEN** both show the new files, and the folder where it was moved

### Requirement: Missing records are followed again
The catalog SHALL keep the names of the move records it followed. When a sync finds a record in the bucket that the local catalog did not follow to its end, also after a download, it SHALL follow all of them again in their order, send the catalog to the bucket, and say how many files went back to the folder chosen. While S3 refuses one of the records, it SHALL change nothing and warn. A move made meanwhile SHALL be kept.

#### Scenario: Catalog saved by an older version
- **WHEN** a folder was moved, and a computer with an IceDepot from before moves archives a file and saves its catalog
- **THEN** the next sync of the first computer shows the new file and the folder where it was moved, and so does the bucket's newest catalog

#### Scenario: Move that stopped
- **WHEN** IceDepot stops after the record was written and before the catalog was changed
- **THEN** the next sync shows the files where they were moved

#### Scenario: Record refused
- **WHEN** a record is missing in the catalog and S3 refuses one
- **THEN** every file stays where it was shown, the sync warns, and the next sync tries again

### Requirement: Delete says where a moved file is shown
The plan of a delete from the archive SHALL name, for each moved file, the place where IceDepot shows it, next to the path it was archived from.

#### Scenario: Another file at the old path
- **WHEN** `Y/a.jpg` was moved to `Z`, `X/a.jpg` was moved to `Y`, and the user deletes `data/Y/a.jpg`
- **THEN** the plan says that IceDepot shows this file as `Z/a.jpg`

### Requirement: Live Photo parts in two folders
When the photo of a Live Photo is shown in one folder and its video in another, as when the video was archived after the photo was moved, each folder SHALL list the part it holds. Moving either part SHALL bring both together.

#### Scenario: Video archived later
- **WHEN** `live/IMG_9.jpg` was moved to `Family`, then `live/IMG_9.mov` is archived
- **THEN** `live` lists the video, and `Family` lists the photo, which still plays it

### Requirement: Move page
"Move to…" for ticked files and folders and in the viewer, and "Move this folder" on a folder's page, SHALL open a page that names what will move and shows all folders to choose one, with a field for a new folder in it. Showing the page SHALL change nothing. It SHALL work with the keyboard and without JavaScript. After a refused move, the page SHALL keep what was chosen and say why. An error's own text SHALL NOT be shown.

#### Scenario: Ticked files
- **WHEN** the user ticks 3 files, presses "Move to…" and chooses `Family`
- **THEN** the page they were ticked on is shown again, with "3 files moved to Family"

#### Scenario: Ticked folders
- **WHEN** the user ticks `trips/Samui` and `trips/Alps`, presses "Move to…" and chooses `Family`
- **THEN** their files show in `Family/Samui` and `Family/Alps`, and one "Undo" brings both folders back

#### Scenario: One folder into another ticked one
- **WHEN** the user ticks `Samui` and `Alps` and chooses `Alps`
- **THEN** nothing is moved, and the message says that a folder cannot be moved into itself

#### Scenario: Cancelled
- **WHEN** the user opens "Move this folder" and presses "Cancel"
- **THEN** the same folder is shown again

#### Scenario: Signed out
- **WHEN** the user sends the form while signed out
- **THEN** nothing is moved, and the page keeps the choices and leads to the sign-in

### Requirement: Drag and drop
On the folder pages, a file, a subfolder or a folder of the tree SHALL be movable by dragging it onto a folder of the page, of the tree or of the path in the header. Dragging a ticked file or folder SHALL move everything ticked on the page. The folder under the pointer SHALL be marked, and one that something dragged cannot go into SHALL NOT be. A closed branch of the tree SHALL open when the pointer stays on it.

#### Scenario: Onto the tree
- **WHEN** the user ticks two files and drags one of them onto `Family` in the tree
- **THEN** both files show in `Family`

#### Scenario: Folder and file together
- **WHEN** the user ticks the folder `Samui` and a file, and drags the folder onto `Family`
- **THEN** both show in `Family`

#### Scenario: Onto a ticked folder
- **WHEN** the user ticks the folders `Samui` and `Alps` and drags one over the other
- **THEN** it is not marked, and dropping there moves nothing

### Requirement: Undo and put back
After a move, the page SHALL say how many files went where, and offer "Undo", which shows them where they were before. For files moved earlier, the Move page SHALL offer "Put back where archived from". Both SHALL write a record of their own. An undo SHALL be refused when a file was moved on since.

#### Scenario: Undo
- **WHEN** the user moves a folder and presses "Undo"
- **THEN** its files show where they were, and the page says so

### Requirement: Moving is explained
The Folders page SHALL say in one line on its first page how to sort files, and that the files in Deep Archive do not change. Its help (specs/in-app-help) SHALL say the rest: that nothing changes on the computer either, and that files archived later show in the folder they are archived into, also when that folder was moved. The Move page SHALL say that nothing changes in Deep Archive or on the computer.

#### Scenario: First visit
- **WHEN** the user opens Folders
- **THEN** one line below the title says to drag files or folders to sort them, and that the files in Deep Archive do not change

### Requirement: Sync after a move
After a move on the pages, IceDepot SHALL start a catalog sync in the background. When a sync is under way, one more SHALL follow it. During an upload none SHALL start: the upload saves the catalog when it ends.

#### Scenario: Two moves in a row
- **WHEN** the user moves a second folder while the sync of the first move runs
- **THEN** one more sync runs after it, and the bucket's newest catalog holds both moves

### Requirement: Move command
`icedepot move <file or folder>... --to <folder>` SHALL print what will move and where, ask, then move and sync the catalog. Files and folders are named as `icedepot folders` shows them; `--to /` is the top. `--back` instead of `--to` SHALL put them back where they were archived from, and `--yes` SHALL skip the question. It SHALL exit with 1 when nothing was moved because of an error or the answer.

#### Scenario: Folder moved
- **WHEN** the user runs `icedepot move trips/Samui --to Family` and answers yes
- **THEN** the files show under `Family/Samui`, and the output says that the files in Deep Archive are not touched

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
