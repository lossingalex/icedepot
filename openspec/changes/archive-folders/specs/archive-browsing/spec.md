## MODIFIED Requirements

### Requirement: Folder view
`GET /browse` SHALL list the folders at the top of the archive, and `GET /browse?collection=<name>&path=<folder>` that folder's subfolders and the files directly in it, by name ignoring case unless another order is chosen, as thumbnails or as a tree. Files SHALL be listed where they are shown, which a move can change. Each folder SHALL show the number and size of all files below it. An unknown folder SHALL get a 404 with a message and a way back to all folders.

#### Scenario: Nested folders
- **WHEN** a folder at the top holds `Koh Samui/IMG_1.jpg`, `Koh Samui/beach/IMG_2.jpg` and `notes.txt`
- **THEN** it shows the folder `Koh Samui` with 2 files and the file `notes.txt`, and `Koh Samui` shows the folder `beach` with 1 file and the file `IMG_1.jpg`

#### Scenario: Unknown folder
- **WHEN** the browser asks for a folder that holds no archived file and that the user did not make
- **THEN** the server answers 404

#### Scenario: Moved file
- **WHEN** `photos-2019/notes.txt` was moved into the folder `papers`
- **THEN** `papers` shows `notes.txt`, and `photos-2019` does not

### Requirement: Folder pictures
Each folder SHALL be shown as a folder icon with its name beside it, on the folder pages. The icon SHALL hold the thumbnail of the newest file below it that has one, else nothing.

#### Scenario: Folder of photos
- **WHEN** a folder holds photos with thumbnails
- **THEN** its icon is a folder with the thumbnail of the newest one in it

#### Scenario: Text files only
- **WHEN** a folder holds only text files
- **THEN** it shows the folder icon with nothing in it

### Requirement: Folder header
The page of a folder SHALL start with a button back to the folder above that names it, the path as links to each folder above, the folder's name, the number of files below it with their size, and the number of folders directly in it.

#### Scenario: Two levels down
- **WHEN** the user opens `beach` in `Koh Samui` in `photos-2019`
- **THEN** the button leads back to `Koh Samui`, and the path links to all folders, `photos-2019` and `Koh Samui`

#### Scenario: A collection
- **WHEN** the user opens `photos-2019`
- **THEN** the button leads back to all folders

### Requirement: Folder tree
The Tree display SHALL start with "All folders", show all folders at the top with the folders below them, and mark the folder shown. The chosen folder and those above it SHALL be open. The arrow of a folder SHALL open it in the tree without leaving the page, and the name SHALL show its content. A folder without subfolders SHALL have no arrow. Without JavaScript, the name of a folder SHALL still open it in the tree.

#### Scenario: Open a branch
- **WHEN** the user presses the arrow of `photos-2019` while another folder is shown
- **THEN** its folders appear below it, and the content shown on the right stays

#### Scenario: Another branch
- **WHEN** the user shows `Koh Samui/beach` and presses the name of another folder at the top in the tree
- **THEN** the content of that folder is shown

### Requirement: Long and deep trees
A tree longer or deeper than its place on the page SHALL start at the folder shown, and the name of a folder SHALL stay readable at any depth.

#### Scenario: Ten levels down
- **WHEN** the user shows a folder ten levels below the top
- **THEN** the tree is scrolled to that folder, and its name is on one line

### Requirement: Empty folder on the pages
A folder the user made SHALL be shown in both displays, in the tree and by `icedepot folders`, also with no file in it, in its order among the others and marked as empty. Its page SHALL say that it is empty and how to fill it. It SHALL NOT be a choice among the library's folders while no file is in it.

#### Scenario: Empty folder opened
- **WHEN** the user made `Family` and opens it
- **THEN** the page says "This folder is empty" and how to move files into it
