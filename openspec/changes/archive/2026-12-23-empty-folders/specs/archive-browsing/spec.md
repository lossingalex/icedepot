## ADDED Requirements

### Requirement: Empty folder on the pages
A folder the user made SHALL be shown in both displays, in the tree and by `icedepot folders`, also with no file in it, in its order among the others and marked as empty. Its page SHALL say that it is empty and how to fill it. It SHALL NOT be a choice in the library's collections while no file is in it.

#### Scenario: Empty folder opened
- **WHEN** the user made `Family` and opens it
- **THEN** the page says "This folder is empty" and how to move files into it

## MODIFIED Requirements

### Requirement: Folder view
`GET /browse` SHALL list the collections of the archive, and `GET /browse?collection=<name>&path=<folder>` that folder's subfolders and the files directly in it, by name ignoring case unless another order is chosen, as thumbnails or as a tree. Files SHALL be listed where they are shown, which a move can change. Each collection and subfolder SHALL show the number and size of all files below it. An unknown collection or folder SHALL get a 404 with a message and a way back to all folders.

#### Scenario: Nested folders
- **WHEN** a collection holds `Koh Samui/IMG_1.jpg`, `Koh Samui/beach/IMG_2.jpg` and `notes.txt`
- **THEN** its top folder shows the folder `Koh Samui` with 2 files and the file `notes.txt`, and `Koh Samui` shows the folder `beach` with 1 file and the file `IMG_1.jpg`

#### Scenario: Unknown folder
- **WHEN** the browser asks for a folder that holds no archived file and that the user did not make
- **THEN** the server answers 404

#### Scenario: Moved file
- **WHEN** `photos-2019/notes.txt` was moved into the collection `papers`
- **THEN** `papers` shows `notes.txt`, and `photos-2019` does not
