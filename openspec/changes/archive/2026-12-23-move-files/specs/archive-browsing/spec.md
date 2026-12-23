## MODIFIED Requirements

### Requirement: Folder view
`GET /browse` SHALL list the collections of the archive, and `GET /browse?collection=<name>&path=<folder>` that folder's subfolders and the files directly in it, sorted by name ignoring case, as thumbnails or as a tree. Files SHALL be listed at the place they are shown, which a move can change. Each collection and subfolder SHALL show the number and size of all files below it. An unknown collection or folder SHALL get a 404 with a message and a way back to all folders.

#### Scenario: Nested folders
- **WHEN** a collection holds `Koh Samui/IMG_1.jpg`, `Koh Samui/beach/IMG_2.jpg` and `notes.txt`
- **THEN** its top folder shows the folder `Koh Samui` with 2 files and the file `notes.txt`, and `Koh Samui` shows the folder `beach` with 1 file and the file `IMG_1.jpg`

#### Scenario: Unknown folder
- **WHEN** the browser asks for a folder with no archived file below it
- **THEN** the server answers 404

#### Scenario: Moved file
- **WHEN** `photos-2019/notes.txt` was moved into the collection `papers`
- **THEN** `papers` shows `notes.txt`, and `photos-2019` does not

### Requirement: Folder tree
The Tree display SHALL start with "All folders", show all collections with the folders below them, and mark the folder shown. The chosen folder and those above it SHALL be open. The arrow of a folder SHALL open it in the tree without leaving the page, and the name SHALL show its content. A folder without subfolders SHALL have no arrow. Without JavaScript, the name of a folder SHALL still open it in the tree.

#### Scenario: Open a branch
- **WHEN** the user presses the arrow of `photos-2019` while another collection is shown
- **THEN** its folders appear below it, and the content shown on the right stays

#### Scenario: Another branch
- **WHEN** the user shows `Koh Samui/beach` and presses the name of another collection in the tree
- **THEN** the content of that collection is shown

## ADDED Requirements

### Requirement: Moved file in the viewer
The page of a file and the viewer SHALL offer to move the file. For a moved file they SHALL show the folder it is shown in, and the path it was archived from.

#### Scenario: Moved file
- **WHEN** a file archived from `phone/IMG_1.jpg` was moved to `Family/IMG_1.jpg`
- **THEN** its page shows the folder `Family` and "Archived as `phone/IMG_1.jpg`"
