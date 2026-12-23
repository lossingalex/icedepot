## MODIFIED Requirements

### Requirement: Folder view
`GET /browse` SHALL list the collections of the archive, and `GET /browse?collection=<name>&path=<folder>` that folder's subfolders and the files directly in it, sorted by name ignoring case, as thumbnails or as a tree. Each collection and subfolder SHALL show the number and total size of all files below it. An unknown collection or folder SHALL get a 404 with a message and a way back to all folders.

#### Scenario: Nested folders
- **WHEN** a collection holds `Koh Samui/IMG_1.jpg`, `Koh Samui/beach/IMG_2.jpg` and `notes.txt`
- **THEN** its top folder shows the folder `Koh Samui` with 2 files and the file `notes.txt`, and `Koh Samui` shows the folder `beach` with 1 file and the file `IMG_1.jpg`

#### Scenario: Unknown folder
- **WHEN** the browser asks for a folder with no archived file below it
- **THEN** the server answers 404

## ADDED Requirements

### Requirement: Folder header
The page of a folder SHALL start with a button back to the folder above that names it, the path as links to each folder above, the folder's name, the number of files below it with their size, and the number of folders directly in it.

#### Scenario: Two levels down
- **WHEN** the user opens `beach` in `Koh Samui` in `photos-2019`
- **THEN** the button leads back to `Koh Samui`, and the path links to all folders, `photos-2019` and `Koh Samui`

#### Scenario: A collection
- **WHEN** the user opens the collection `photos-2019`
- **THEN** the button leads back to all folders

### Requirement: Two displays of folders
The folder pages SHALL offer two displays, Thumbnails and Tree, in a switch that marks the one shown. Thumbnails SHALL be shown until the user chooses. The choice SHALL be kept in this browser for the other folders and later visits. An unknown display SHALL count as Thumbnails.

#### Scenario: Kept
- **WHEN** the user chooses Tree in one folder, then opens Folders from the menu
- **THEN** the tree is shown

### Requirement: Folder tree
The Tree display SHALL show all collections with the folders below them, and mark the folder shown. The chosen folder and those above it SHALL be open. The arrow of a folder SHALL open it in the tree without leaving the page, and the name SHALL show its content. A folder without subfolders SHALL have no arrow. Without JavaScript, the name of a folder SHALL still open it in the tree.

#### Scenario: Open a branch
- **WHEN** the user presses the arrow of `photos-2019` while another collection is shown
- **THEN** its folders appear below it, and the content shown on the right stays

#### Scenario: Another branch
- **WHEN** the user shows `Koh Samui/beach` and presses the name of another collection in the tree
- **THEN** the content of that collection is shown

### Requirement: Long and deep trees
A tree longer or deeper than its place on the page SHALL start at the folder shown, and the name of a folder SHALL stay readable at any depth.

#### Scenario: Ten levels down
- **WHEN** the user shows a folder ten levels below its collection
- **THEN** the tree is scrolled to that folder, and its name is on one line

### Requirement: Branch that cannot be read
When the folders of a branch of the tree cannot be read, the tree SHALL say so in their place, and opening the arrow again SHALL read them again.

#### Scenario: No answer
- **WHEN** the user presses an arrow while IceDepot is stopped, then again once it runs
- **THEN** the branch first says that IceDepot did not answer, then shows its folders

### Requirement: List of a folder
In the Tree display, the content of the folder SHALL be a list: its subfolders with the number and size of their files, then its files with a small thumbnail or the icon of their type, their date and their size, 200 per page. Choosing a file, ticking files, adding to the restore basket and the state words SHALL work as in the thumbnail grid.

#### Scenario: Files ticked
- **WHEN** the user ticks two files of the list and adds them to the restore basket
- **THEN** the basket holds them, and the same folder is shown again as a tree with "2 files added"
