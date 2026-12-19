# archive-browsing Specification

## Purpose

Let the user look through the archive without a restore: a folder view as on their computer, a timeline by capture date, and a thumbnail grid with a lightbox, read from the local catalog and the preview route only.

## Requirements

### Requirement: Browse from the catalog only
The folder view, the timeline and the lightbox SHALL read only the local catalog and the preview route. They SHALL show the verified objects of the bucket of the catalog's latest batch, SHALL never request a restore, never read under `data/`, and never write anything.

#### Scenario: Empty catalog
- **WHEN** nothing is archived yet
- **THEN** the folder view and the timeline say that nothing is archived yet and link to the archive page

#### Scenario: Not verified
- **WHEN** an object is still uploading or missing
- **THEN** it is not listed

### Requirement: Folder view
`GET /browse` SHALL list the collections of the archive with their number of files and total size. `GET /browse?collection=<name>&path=<folder>` SHALL list that folder's subfolders (with their number of files and total size, counting all files below them) and the files directly in it, in a thumbnail grid, sorted by name ignoring case. It SHALL show the path as links to each parent folder. An unknown collection or folder SHALL get a 404 with a message.

#### Scenario: Nested folders
- **WHEN** a collection holds `Koh Samui/IMG_1.jpg`, `Koh Samui/beach/IMG_2.jpg` and `notes.txt`
- **THEN** its top folder shows the folder `Koh Samui` with 2 files and the file `notes.txt`, and `Koh Samui` shows the folder `beach` with 1 file and the file `IMG_1.jpg`

#### Scenario: Unknown folder
- **WHEN** the browser asks for a folder with no archived file below it
- **THEN** the server answers 404

### Requirement: Timeline
`GET /timeline` SHALL list the years and months that have archived files, newest first, with the number of files in each month. The date of a file SHALL be its capture date, or its modified time in local time when it has none. `GET /timeline?month=<YYYY-MM>` SHALL show that month's files in a thumbnail grid, oldest first. A month that is not written `YYYY-MM` SHALL get a 400 with a message.

#### Scenario: Months
- **WHEN** two photos are taken in July 2019 and one video in March 2021
- **THEN** the timeline shows March 2021 with 1 file before July 2019 with 2 files

#### Scenario: Wrong month
- **WHEN** the browser asks for `/timeline?month=2019-13`
- **THEN** the server answers 400 and names the value

### Requirement: Thumbnail grid
Each file in a grid SHALL show its grid thumbnail from `/previews/<SHA-256>/s256` when the catalog records one, otherwise the icon of its type, with its name as the text alternative. Each tile SHALL link to the file's largest stored still: the photo preview `p1600`, else `p1024`, else `p512`, else the poster, else the thumbnail. A grid SHALL show at most 200 files per page with links to the previous and next pages.

#### Scenario: Photo without preview
- **WHEN** a photo has a grid thumbnail and no photo preview
- **THEN** its tile links to `/previews/<SHA-256>/s256`

#### Scenario: Photos with different preview sizes
- **WHEN** a folder holds a photo with `p1600` and a photo with `p512`
- **THEN** their tiles link to `/previews/<SHA-256>/p1600` and `/previews/<SHA-256>/p512`

#### Scenario: Many files
- **WHEN** a folder holds 250 files
- **THEN** the first page shows 200 and links to a second page with 50

### Requirement: Lightbox
With JavaScript on, choosing a tile SHALL open the file in a dialog over the grid: a photo in its largest stored still, a video playing its longest stored clip (`clip480`, else `clip480-5s`) when one is stored, else its poster. The dialog SHALL have previous, next and close buttons, and SHALL answer the left and right arrow keys and Escape. The script SHALL be served from the app's own `static/` folder with no inline script, and the grid SHALL work without it.

#### Scenario: Video with clip
- **WHEN** the user opens a video tile whose 10-second clip is stored
- **THEN** the dialog plays `/previews/<SHA-256>/clip480`

#### Scenario: Video with a 5-second clip
- **WHEN** the user opens a video tile whose only clip is the 5-second one
- **THEN** the dialog plays `/previews/<SHA-256>/clip480-5s`

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** choosing a tile opens the preview itself

### Requirement: Gallery page
`GET /gallery` SHALL show a search form and the matching files in the thumbnail grid with the lightbox, 200 files per page, with the number of files found. It SHALL search the catalog as catalog-search does, best match first when words are typed and newest first otherwise.

#### Scenario: Whole archive
- **WHEN** the user opens `/gallery` with nothing typed
- **THEN** every archived file is shown, newest first

#### Scenario: No match
- **WHEN** nothing matches the search
- **THEN** the page says that no archived file matches

### Requirement: Gallery search form
The gallery form SHALL take words (`q`), types (`type`, repeated), first and last capture day (`from`, `to`), smallest and largest size (`min_size`, `max_size`), camera, collection and order (`sort`), named as for `/api/search`. It SHALL be sent with GET, so it works without JavaScript, and SHALL keep the values it was sent with.

#### Scenario: Words and a type
- **WHEN** the user searches `samui` with the type Photos
- **THEN** only the photos with `samui` in their path are shown, and the box still holds `samui`

### Requirement: Gallery refusals
A wrong value in the gallery form SHALL get a 400 with the message, still showing the form.

#### Scenario: Wrong size
- **WHEN** the user asks for a smallest size of `lots`
- **THEN** the server answers 400 and the page names the value

### Requirement: Add files to the restore basket from the browse pages
The gallery, folder and timeline pages SHALL show a tick box on each file of a grid and a button that adds the files ticked to the restore basket. The gallery SHALL also offer to add every file its search finds, the folder page every file of the folder and its subfolders, and the timeline every file of the month shown. These buttons SHALL send forms with the CSRF token and SHALL bring the user back to the same page with the number of files added. Pages SHALL link to the Restore page.

#### Scenario: Two files ticked
- **WHEN** the user ticks two files on the gallery and adds them
- **THEN** the basket holds those two files and the gallery shows "2 files added to the restore basket"

#### Scenario: Whole month
- **WHEN** the user adds every file of March 2019 from the timeline
- **THEN** the basket holds every verified file of that month

### Requirement: Live Photos shown as one item
A verified photo and a verified video of the same bucket and collection, in the same folder and with the same name before the extension, the video 5 seconds long or shorter, SHALL be shown as one Live Photo. A video longer than 5 seconds, or whose length is not recorded, SHALL be shown on its own.

#### Scenario: Live Photo in a folder
- **WHEN** a folder holds `IMG_0001.HEIC` and the 3-second video `IMG_0001.MOV`
- **THEN** the grid shows one tile for `IMG_0001.HEIC` with a "Live" mark, and no tile for the video

#### Scenario: Long video with the same name
- **WHEN** a folder holds `IMG_0002.JPG` and the 40-second video `IMG_0002.MOV`
- **THEN** the grid shows both tiles

### Requirement: Live Photo in the grid and lightbox
The folder view, the timeline and the gallery SHALL leave a Live Photo's video out of the grid and show its photo with a "Live" mark. With JavaScript on, the lightbox SHALL show the photo's still with the video's longest stored clip ready to play from it.

#### Scenario: Lightbox
- **WHEN** the user opens a Live Photo tile whose video has a stored clip
- **THEN** the dialog shows the still with the clip `/previews/<SHA-256 of the video>/<clip variant>` ready to play

### Requirement: Delete from the lightbox
The lightbox SHALL have a Delete link to `/delete?id=<object id>`, a page that shows the delete plan and the early-deletion charge with a form. The page SHALL delete only when the form carries the CSRF token and the word `delete` typed in its box, and SHALL show fixed texts only, with error details in the server's log.

#### Scenario: Word not typed
- **WHEN** the form is sent without the word `delete`
- **THEN** the page says nothing was deleted, and nothing is

#### Scenario: Deleted
- **WHEN** the form is sent with the word `delete` and the admin role is available
- **THEN** the file is deleted and the page says so

### Requirement: File type icons
A file with no thumbnail SHALL show an icon of its type, by its extension: photo, video, PDF, document, spreadsheet, presentation, text, audio or compressed archive, and a separate icon for every other type. The icons SHALL be SVG files of IceDepot's own, served from the app's `static/` folder, with no script and no outside link.

#### Scenario: Spreadsheet
- **WHEN** a folder holds `budget.xlsx`
- **THEN** its tile shows `/static/icons/spreadsheet.svg` and its name

#### Scenario: Unknown type
- **WHEN** a folder holds `thing.xyz`
- **THEN** its tile shows `/static/icons/unknown.svg` and its name
