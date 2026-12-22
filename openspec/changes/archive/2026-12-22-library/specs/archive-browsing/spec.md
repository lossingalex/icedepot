## MODIFIED Requirements

### Requirement: Browse from the catalog only
The library, the folder view and the lightbox SHALL read only the local catalog, the local restore records and the preview route. They SHALL show the verified objects of the bucket of the catalog's latest batch, SHALL never request a restore, never read under `data/`, and never write anything.

#### Scenario: Empty catalog
- **WHEN** nothing is archived yet
- **THEN** the folder view and the library say that nothing is archived yet and link to the archive page

#### Scenario: Not verified
- **WHEN** an object is still uploading or missing
- **THEN** it is not listed

### Requirement: Folder view
`GET /browse` SHALL list the collections of the archive, and `GET /browse?collection=<name>&path=<folder>` that folder's subfolders and the files directly in it, in a thumbnail grid, sorted by name ignoring case. Each collection and subfolder SHALL show the number and total size of all files below it. The path SHALL be shown as links to each parent folder. An unknown collection or folder SHALL get a 404 with a message.

#### Scenario: Nested folders
- **WHEN** a collection holds `Koh Samui/IMG_1.jpg`, `Koh Samui/beach/IMG_2.jpg` and `notes.txt`
- **THEN** its top folder shows the folder `Koh Samui` with 2 files and the file `notes.txt`, and `Koh Samui` shows the folder `beach` with 1 file and the file `IMG_1.jpg`

#### Scenario: Unknown folder
- **WHEN** the browser asks for a folder with no archived file below it
- **THEN** the server answers 404

### Requirement: Add files to the restore basket from the browse pages
The library and folder pages SHALL show a tick box on each file of a grid and, once a file is ticked, a bar that adds the ticked files to the restore basket. The library SHALL also offer to add every file of a search or filter that fits in a basket, and the folder page every file of the folder and its subfolders. These buttons SHALL send forms with the CSRF token and SHALL bring the user back to the same page with the number of files added.

#### Scenario: Two files ticked
- **WHEN** the user ticks two files in the library and adds them
- **THEN** the basket holds those two files and the library shows "2 files added to the restore basket"

#### Scenario: Whole month
- **WHEN** the user adds every file of March 2019 from the library
- **THEN** the basket holds every verified file of that month

### Requirement: Live Photo in the grid and lightbox
The folder view and the library SHALL leave a Live Photo's video out of the grid and show its photo with a "Live" mark. With JavaScript on, the lightbox SHALL show the photo's still with the video's longest stored clip ready to play from it.

#### Scenario: Lightbox
- **WHEN** the user opens a Live Photo tile whose video has a stored clip
- **THEN** the dialog shows the still with the clip `/previews/<SHA-256 of the video>/<clip variant>` ready to play

## REMOVED Requirements

### Requirement: Timeline
**Reason**: The library shows the same files under their months.
**Migration**: `/timeline` and `/timeline?month=<YYYY-MM>` lead to the library. `icedepot timeline` stays.

### Requirement: Gallery page
**Reason**: Replaced by the library.
**Migration**: `/gallery` leads to `/library` with the same search.

### Requirement: Gallery search form
**Reason**: Replaced by the library's search and filters, with the same names.
**Migration**: Use `/library`.

### Requirement: Gallery refusals
**Reason**: Replaced by "Library refusals".
**Migration**: Use `/library`.

## ADDED Requirements

### Requirement: Folder pictures
Each collection and subfolder SHALL show the thumbnail of the newest file below it that has one, else a folder icon.

#### Scenario: Text files only
- **WHEN** a folder holds only text files
- **THEN** it shows the folder icon

### Requirement: Library
`GET /library` SHALL show the archived files that match a search, 200 per page, with their number and size: newest first, or the best match first when words are typed, unless another order is chosen.

#### Scenario: Whole archive
- **WHEN** the user opens `/library`
- **THEN** every archived file is there, newest first

#### Scenario: No match
- **WHEN** nothing matches the search
- **THEN** the page says that no archived file matches

### Requirement: Months and years
In order of date, the library SHALL show files under a heading for each month, with the number of files of the whole month, and a link to where each year starts, on whichever page that is. The date of a file SHALL be its capture date, or its modified time in local time when it has none.

#### Scenario: Months
- **WHEN** two photos and a text file date from July 2019 and one video from March 2021
- **THEN** March 2021 with 1 file comes before July 2019 with 3 files

#### Scenario: Year on another page
- **WHEN** 210 files date from 2024 and 40 from 2022
- **THEN** the link to 2022 opens the second page where 2022 starts

### Requirement: Library search and filters
The library SHALL take words (`q`), types (`type`, repeated), first and last capture day (`from`, `to`), smallest and largest size (`min_size`, `max_size`), camera, collection and order (`sort`), named as for `/api/search`, and `state` (`ready` or `restoring`). Each type that is there, and each state, SHALL be one link with its number of files. Search and filters SHALL be sent with GET, work without JavaScript and keep their values.

#### Scenario: Words and a type
- **WHEN** the user searches `samui` and chooses Photos
- **THEN** only the photos with `samui` in their path are shown, the box still holds `samui`, and Videos still shows how many videos match

#### Scenario: Ready files
- **WHEN** one restored file can be downloaded and the user chooses Ready
- **THEN** only that file is shown

### Requirement: Library refusals
A wrong value in the library's search SHALL get a 400 with the message, still showing the form.

#### Scenario: Wrong size
- **WHEN** the user asks for a smallest size of `lots`
- **THEN** the server answers 400 and the page names the value

### Requirement: Old addresses
`/gallery` SHALL lead to the library with the same search, and `/timeline?month=<YYYY-MM>` to the library with that month's days, oldest first. Without a month, or with one that is not a month, `/timeline` SHALL lead to the whole library.

#### Scenario: Bookmark of a month
- **WHEN** the browser opens `/timeline?month=2019-07`
- **THEN** it is sent to the library with the files from 2019-07-01 to 2019-07-31

### Requirement: Choosing files
The bar SHALL show the number and size of the files ticked and a button to clear them. With JavaScript on, each month SHALL have a button that ticks or clears all its files on the page, and Shift with a click SHALL tick every file between two.

#### Scenario: Whole month
- **WHEN** the user presses Select month at July 2019 with 3 files
- **THEN** the bar shows 3 files and their size, and adding them puts those 3 in the basket

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled and the user ticks two files
- **THEN** the bar shows and adds those two files

### Requirement: State words on files
A file being restored SHALL show Restoring, and one whose restored copy can still be downloaded SHALL show Ready, in the library and the folder view, from the local restore records. When the records cannot be read, the pages SHALL work without the words.

#### Scenario: Copy ended
- **WHEN** the restored copy of a file ended yesterday
- **THEN** the file shows neither word
