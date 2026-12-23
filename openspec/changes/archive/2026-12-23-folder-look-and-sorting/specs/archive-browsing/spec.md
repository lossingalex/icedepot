# archive-browsing Delta

## MODIFIED Requirements

### Requirement: Folder view
`GET /browse` SHALL list the collections of the archive, and `GET /browse?collection=<name>&path=<folder>` that folder's subfolders and the files directly in it, by name ignoring case unless another order is chosen, as thumbnails or as a tree. Files SHALL be listed where they are shown, which a move can change. Each collection and subfolder SHALL show the number and size of all files below it. An unknown collection or folder SHALL get a 404 with a message and a way back to all folders.

#### Scenario: Nested folders
- **WHEN** a collection holds `Koh Samui/IMG_1.jpg`, `Koh Samui/beach/IMG_2.jpg` and `notes.txt`
- **THEN** its top folder shows the folder `Koh Samui` with 2 files and the file `notes.txt`, and `Koh Samui` shows the folder `beach` with 1 file and the file `IMG_1.jpg`

#### Scenario: Unknown folder
- **WHEN** the browser asks for a folder with no archived file below it
- **THEN** the server answers 404

#### Scenario: Moved file
- **WHEN** `photos-2019/notes.txt` was moved into the collection `papers`
- **THEN** `papers` shows `notes.txt`, and `photos-2019` does not

### Requirement: Folder pictures
Each collection and subfolder SHALL be shown as a folder icon with its name beside it, on the folder pages. The icon SHALL hold the thumbnail of the newest file below it that has one, else nothing.

#### Scenario: Folder of photos
- **WHEN** a folder holds photos with thumbnails
- **THEN** its icon is a folder with the thumbnail of the newest one in it

#### Scenario: Text files only
- **WHEN** a folder holds only text files
- **THEN** it shows the folder icon with nothing in it

### Requirement: List of a folder
In the Tree display, the content of the folder SHALL be a list with the columns Name, Type, Date and Size: its subfolders with the number and size of their files and the date of the newest one, then its files with a small thumbnail or the icon of their type, 200 per page. Choosing a file, ticking files, adding to the restore basket and the state words SHALL work as in the thumbnail grid.

#### Scenario: Files ticked
- **WHEN** the user ticks two files of the list and adds them to the restore basket
- **THEN** the basket holds them, and the same folder is shown again as a tree with "2 files added"

#### Scenario: Types
- **WHEN** a folder holds the subfolder `beach`, `a.jpg`, `b.pdf` and `c.xyz`
- **THEN** their types are Folder, Photo, PDF and File

## ADDED Requirements

### Requirement: Order of the list
The title of each column of the list SHALL sort it by that column, over all its pages, from the first page; choosing the title again SHALL turn the order round. Folders SHALL come before files in every order, and equal ones SHALL be sorted by name. A date and a size SHALL start with the newest and the largest. A Live Photo SHALL be one line, in the place of its photo, and SHALL count as one file for the pages.

#### Scenario: Largest first
- **WHEN** the user presses "Size" in a folder with two subfolders and 250 files
- **THEN** the larger subfolder is first, then the other, then the files from the largest, and the second page goes on in that order

#### Scenario: Turned round
- **WHEN** the user presses "Size" again
- **THEN** the smaller subfolder is first, then the other, then the files from the smallest

#### Scenario: Live Photos by type
- **WHEN** a folder holds 200 Live Photos, and the user sorts it by type
- **THEN** one page lists the 200 photos

### Requirement: Order is shown and kept
The title of the column SHALL show the order, also to a screen reader. The order SHALL be kept in this browser for the list of other folders and for later visits. An unknown order SHALL count as by name. The Thumbnails display SHALL stay sorted by name.

#### Scenario: Kept
- **WHEN** the user sorts one folder by date, then opens another
- **THEN** it is sorted by date

### Requirement: Titles that close a part
In the Thumbnails display, the folders and the files of a folder SHALL each have a title with their number that closes and opens that part, also with the keyboard and without JavaScript. With JavaScript, a part the user closed SHALL stay closed in the next folders that hold both folders and files, until the browser is closed. A page with only one part SHALL show it open.

#### Scenario: Folders closed
- **WHEN** the user closes "Folders" in a folder with folders and files, then opens the second page of its files
- **THEN** the second page starts with "Folders" closed and the files below it

#### Scenario: Only folders
- **WHEN** "Folders" is closed and the user opens a folder that holds only folders
- **THEN** they are shown

### Requirement: Tiles of the folder pages
In the Thumbnails display, each file SHALL show its whole picture, not cut, with its name, its type and its date below.

#### Scenario: Upright photo
- **WHEN** a folder holds a photo taken upright
- **THEN** its tile shows all of it, with "Photo" and its date under its name
