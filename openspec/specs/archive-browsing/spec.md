# archive-browsing Specification

## Purpose

Let the user look through the archive without a restore: a folder view as on their computer, a timeline by capture date, and a thumbnail grid with a lightbox, read from the local catalog and the preview route only.

## Requirements

### Requirement: Browse from the catalog only
The library, the folder view, the page of a file and the viewer SHALL read only the local catalog, the local restore records and the preview route. They SHALL show the verified objects of the bucket of the catalog's latest batch, SHALL never request a restore, never read under `data/`, and never write anything, except the restore basket when the user adds files to it.

#### Scenario: Empty catalog
- **WHEN** nothing is archived yet
- **THEN** the folder view and the library say that nothing is archived yet and link to the archive page

#### Scenario: Not verified
- **WHEN** an object is still uploading or missing
- **THEN** it is not listed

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

### Requirement: Thumbnail grid
Each file in a grid SHALL show its grid thumbnail from `/previews/<SHA-256>/s256` when the catalog records one, otherwise the icon of its type, with its name as the text alternative. Each tile SHALL link to the page of the file, which shows its largest stored still: the photo preview `p1600`, else `p1024`, else `p512`, else the poster, else the thumbnail. A grid SHALL show at most 200 files per page with links to the previous and next pages.

#### Scenario: Photo without preview
- **WHEN** a photo has a grid thumbnail and no photo preview
- **THEN** its page and the viewer show `/previews/<SHA-256>/s256`

#### Scenario: Photos with different preview sizes
- **WHEN** a folder holds a photo with `p1600` and a photo with `p512`
- **THEN** the viewer shows `/previews/<SHA-256>/p1600` for one and `/previews/<SHA-256>/p512` for the other

#### Scenario: Many files
- **WHEN** a folder holds 250 files
- **THEN** the first page shows 200 and links to a second page with 50

### Requirement: Add files to the restore basket from the browse pages
The library and folder pages SHALL show a tick box on each file of a grid and, once a file is ticked, a bar that adds the ticked files to the restore basket. The library SHALL also offer to add every file of a search or filter that fits in a basket, and the folder page every file of the folder and its subfolders. These buttons SHALL send forms with the CSRF token and SHALL bring the user back to the same page with the number of files added.

#### Scenario: Two files ticked
- **WHEN** the user ticks two files in the library and adds them
- **THEN** the basket holds those two files and the library shows "2 files added to the restore basket"

#### Scenario: Whole month
- **WHEN** the user adds every file of March 2019 from the library
- **THEN** the basket holds every verified file of that month

### Requirement: Live Photos shown as one item
A verified photo and a verified video of the same bucket and collection, in the same folder and with the same name before the extension, the video 5 seconds long or shorter, SHALL be shown as one Live Photo when their keys also have the same folder and the same name before the extension, apart from a number the archive added. A video longer than 5 seconds, or whose length is not recorded, SHALL be shown on its own.

#### Scenario: Live Photo in a folder
- **WHEN** a folder holds `IMG_0001.HEIC` and the 3-second video `IMG_0001.MOV`
- **THEN** the grid shows one tile for `IMG_0001.HEIC` with a "Live" mark, and no tile for the video

#### Scenario: Long video with the same name
- **WHEN** a folder holds `IMG_0002.JPG` and the 40-second video `IMG_0002.MOV`
- **THEN** the grid shows both tiles

#### Scenario: Stored somewhere else
- **WHEN** a photo and a short video are recorded at the same path before the extension, but the video's key is in another folder
- **THEN** the grid shows both tiles

### Requirement: File type icons
A file with no thumbnail SHALL show an icon of its type, by its extension: photo, video, PDF, document, spreadsheet, presentation, text, audio or compressed archive, and a separate icon for every other type. The icons SHALL be SVG files of IceDepot's own, served from the app's `static/` folder, with no script and no outside link.

#### Scenario: Spreadsheet
- **WHEN** a folder holds `budget.xlsx`
- **THEN** its tile shows `/static/icons/spreadsheet.svg` and its name

#### Scenario: Unknown type
- **WHEN** a folder holds `thing.xyz`
- **THEN** its tile shows `/static/icons/unknown.svg` and its name

### Requirement: Folder pictures
Each folder SHALL be shown as a folder icon with its name beside it, on the folder pages. The icon SHALL hold the thumbnail of the newest file below it that has one, else nothing.

#### Scenario: Folder of photos
- **WHEN** a folder holds photos with thumbnails
- **THEN** its icon is a folder with the thumbnail of the newest one in it

#### Scenario: Text files only
- **WHEN** a folder holds only text files
- **THEN** it shows the folder icon with nothing in it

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
The bar SHALL show the number of folders and of files ticked, their size with everything in the folders, and a button to clear them. With JavaScript on, each month SHALL have a button that ticks or clears all its files on the page, and Shift with a click SHALL tick every file between two.

#### Scenario: Whole month
- **WHEN** the user presses Select month at July 2019 with 3 files
- **THEN** the bar shows 3 files and their size, and adding them puts those 3 in the basket

#### Scenario: Folders and files
- **WHEN** the user ticks two folders of 5 MB each and one file of 1 MB
- **THEN** the bar shows "2 folders and 1 file, 11.0 MB"

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled and the user ticks two files
- **THEN** the bar shows and adds those two files

### Requirement: State words on files
A file being restored SHALL show Restoring, and one whose restored copy can still be downloaded SHALL show Ready, in the library and the folder view, from the local restore records. When the records cannot be read, the pages SHALL work without the words.

#### Scenario: Copy ended
- **WHEN** the restored copy of a file ended yesterday
- **THEN** the file shows neither word

### Requirement: Page of a file
`GET /file?id=<object id>` SHALL show one verified file of the archive: its largest stored still, or its clip to play, the state of its restore in words, its capture date, camera, place, size, dimensions, length, folder, other paths and archive date as far as they are recorded. It SHALL offer to add the file to the restore basket, or lead to its restore, and SHALL link to sharing and deleting it. Any other id SHALL get a 404 with a message.

#### Scenario: A photo
- **WHEN** the user opens the page of an archived photo
- **THEN** the page shows its preview, when it was taken, its size, its folder and "Archived"

#### Scenario: Restored copy ready
- **WHEN** the file's restored copy is ready
- **THEN** the page says until when, and leads to the download instead of the basket

#### Scenario: Not verified
- **WHEN** the id is of a missing file, a file of another bucket, or nothing
- **THEN** the server answers 404

### Requirement: Viewer
With JavaScript on, choosing a tile SHALL open the file full screen over the grid: a photo in its largest stored still, a video playing its longest stored clip (`clip480`, else `clip480-5s`) when one is stored, else its poster, and the icon of its type when it has neither. Beside it the viewer SHALL show what the page of the file shows, and below it the other files of the grid page.

#### Scenario: Video with clip
- **WHEN** the user opens a video tile whose 10-second clip is stored
- **THEN** the viewer plays `/previews/<SHA-256>/clip480`

#### Scenario: Video with a 5-second clip
- **WHEN** the user opens a video tile whose only clip is the 5-second one
- **THEN** the viewer plays `/previews/<SHA-256>/clip480-5s`

#### Scenario: Next file
- **WHEN** the user presses the right arrow key
- **THEN** the next file of the page is shown with its own facts, and no button of the file before is left

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** choosing a tile opens the page of the file

### Requirement: Moving in the viewer
The viewer SHALL have previous, next and close buttons, and SHALL answer the left and right arrow keys, Escape and a swipe. Its script SHALL come from the app's own `static/` folder.

#### Scenario: Arrow keys
- **WHEN** the user presses the left arrow key on the third file, then Escape
- **THEN** the second file is shown, then the grid with that file in focus

### Requirement: Restore basket from the viewer
Adding the file to the restore basket from the viewer SHALL keep the viewer open and say that the file is in the basket. A file already in the open basket SHALL say so instead of offering to add it.

#### Scenario: Added
- **WHEN** the user presses "Add to restore basket" in the viewer
- **THEN** the file is in the basket and the viewer still shows it

### Requirement: Delete from the viewer
The page of a file and the viewer SHALL have a Delete link, next to Share and Move, to `/delete?id=<object id>`, which shows the file's picture, the delete plan and the early-deletion charge with a form. The page SHALL delete only when the form carries the CSRF token and the word `delete` typed in its box, in the viewer as on its own page, and SHALL show fixed texts only, with error details in the server's log. After a delete in the viewer, the grid SHALL be shown again without the file.

#### Scenario: Word not typed
- **WHEN** the form is sent without the word `delete`
- **THEN** the page says nothing was deleted, and nothing is

#### Scenario: Deleted in the viewer
- **WHEN** the user deletes a file in the viewer and closes the message
- **THEN** the grid no longer shows the file

### Requirement: Live Photo in the grid and the viewer
The folder view and the library SHALL leave a Live Photo's video out of the grid and show its photo with a "Live" mark. The viewer and the page of the file SHALL show the photo's still with the video's longest stored clip ready to play from it.

#### Scenario: Viewer
- **WHEN** the user opens a Live Photo tile whose video has a stored clip
- **THEN** the viewer shows the still with the clip `/previews/<SHA-256 of the video>/<clip variant>` ready to play

### Requirement: Folder header
The page of a folder SHALL start with a button back to the folder above that names it, the path as links to each folder above, the folder's name, the number of files below it with their size, and the number of folders directly in it.

#### Scenario: Two levels down
- **WHEN** the user opens `beach` in `Koh Samui` in `photos-2019`
- **THEN** the button leads back to `Koh Samui`, and the path links to all folders, `photos-2019` and `Koh Samui`

#### Scenario: A collection
- **WHEN** the user opens `photos-2019`
- **THEN** the button leads back to all folders

### Requirement: Two displays of folders
The folder pages SHALL offer two displays, Thumbnails and Tree, in a switch that marks the one shown. Thumbnails SHALL be shown until the user chooses. The choice SHALL be kept in this browser for the other folders and later visits. An unknown display SHALL count as Thumbnails.

#### Scenario: Kept
- **WHEN** the user chooses Tree in one folder, then opens Folders from the menu
- **THEN** the tree is shown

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

### Requirement: Branch that cannot be read
When the folders of a branch of the tree cannot be read, the tree SHALL say so in their place, and opening the arrow again SHALL read them again.

#### Scenario: No answer
- **WHEN** the user presses an arrow while IceDepot is stopped, then again once it runs
- **THEN** the branch first says that IceDepot did not answer, then shows its folders

### Requirement: List of a folder
In the Tree display, the content of the folder SHALL be a list with the columns Name, Type, Date and Size: its subfolders with the number and size of their files and the date of the newest one, then its files with a small thumbnail or the icon of their type, 200 per page. Choosing a file, ticking files, adding to the restore basket and the state words SHALL work as in the thumbnail grid.

#### Scenario: Files ticked
- **WHEN** the user ticks two files of the list and adds them to the restore basket
- **THEN** the basket holds them, and the same folder is shown again as a tree with "2 files added"

#### Scenario: Types
- **WHEN** a folder holds the subfolder `beach`, `a.jpg`, `b.pdf` and `c.xyz`
- **THEN** their types are Folder, Photo, PDF and File

### Requirement: Moved file in the viewer
The page of a file and the viewer SHALL offer to move the file. For a moved file they SHALL show the folder it is shown in, and the path it was archived from.

#### Scenario: Moved file
- **WHEN** a file archived from `phone/IMG_1.jpg` was moved to `Family/IMG_1.jpg`
- **THEN** its page shows the folder `Family` and "Archived as `phone/IMG_1.jpg`"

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

### Requirement: Empty folder on the pages
A folder the user made SHALL be shown in both displays, in the tree and by `icedepot folders`, also with no file in it, in its order among the others and marked as empty. Its page SHALL say that it is empty and how to fill it. It SHALL NOT be a choice among the library's folders while no file is in it.

#### Scenario: Empty folder opened
- **WHEN** the user made `Family` and opens it
- **THEN** the page says "This folder is empty" and how to move files into it

### Requirement: Delete from the folders and the library
The page of a folder SHALL have **Delete this folder**, and the bar of what is ticked in the folders and the library SHALL have **Delete…**. Both SHALL lead to the plan of the delete (specs/archive-delete), which changes nothing until it is confirmed and has a way back to the page it came from. They SHALL work without JavaScript.

#### Scenario: Delete a folder
- **WHEN** the user presses "Delete this folder" on `trips/Samui`
- **THEN** a page shows what leaves the archive and what stays, and nothing is deleted yet

#### Scenario: Ticked files
- **WHEN** the user ticks 3 files and presses "Delete…"
- **THEN** the page shows these files, and the video of a ticked Live Photo with it

#### Scenario: Ticked folders
- **WHEN** the user ticks 2 folders and 1 file and presses "Delete…"
- **THEN** one page shows the files of both folders and the file, with one confirmation for all

### Requirement: Delete a file from one folder only
When a file has other places, its delete page SHALL first offer to delete it from this folder only, which leads to the plan of a delete by place (specs/archive-delete), and then the delete with every place.

#### Scenario: File with other places
- **WHEN** the user opens the delete page of a file that was also found at `phone/a.jpg`
- **THEN** the page offers "Delete from this folder only" before the delete with every place

### Requirement: Folders can be ticked
Each folder in the content of a folder page SHALL have a tick box like a file's, in both displays and on the first page, also when it is empty. Folders and files SHALL be tickable together, and Shift with a click SHALL tick every folder and file between two. The folders of the tree SHALL NOT have one. Adding to the restore basket, "Move to…" and "Delete…" SHALL take all that is ticked, a folder with everything in it. They SHALL work without JavaScript.

#### Scenario: Two folders and a file
- **WHEN** the user ticks the folders `Samui` and `Alps` and the file `notes.txt`, and presses "Move to…"
- **THEN** the page names the three, and the move brings all of them to the folder chosen

#### Scenario: Folders at the top
- **WHEN** the user ticks two folders on the first page of Folders
- **THEN** the bar shows "2 folders" with their size, and its buttons work on both

### Requirement: Open a folder in S3
The page of a folder with files SHALL have "Open in S3". When all its files are in the S3 folder of the same name, and that S3 folder holds no other archived file, it SHALL be a link that opens this S3 folder in the AWS console, in a new tab. A folder with no file SHALL NOT have it. IceDepot SHALL work it out from the catalog, without a request to AWS. The link and the help of the page SHALL say what to do when the console refuses: update the AWS setup, or switch to the role IceDepotUser.

#### Scenario: Folder as it was archived
- **WHEN** the user presses "Open in S3" on `trips/Samui`, whose files were never moved
- **THEN** a new tab opens the AWS console at `data/trips/Samui/` in the bucket

#### Scenario: Empty folder
- **WHEN** the user made the folder `Family` and no file is in it
- **THEN** its page has no "Open in S3"

### Requirement: Folder that is elsewhere in S3
In every other case "Open in S3" SHALL open a list that says how S3 differs, with a link to each S3 folder that holds files of this folder, the number of these files, and how many archived files that S3 folder holds when it holds more. Of more than 10 S3 folders it SHALL show the 10 with the most files and the number of the others. It SHALL work without JavaScript.

#### Scenario: Moved folder
- **WHEN** `trips/Samui` was moved to `Family/Samui`, and the user presses "Open in S3" there
- **THEN** a list says that S3 has these files in another folder, with one link, to `data/trips/Samui/`

#### Scenario: Files from two folders
- **WHEN** `Best of` holds 2 files archived in `trips` and 1 archived in `phone`
- **THEN** the list has a link to `data/trips/` and one to `data/phone/`, with the number of files of each

#### Scenario: Files moved out
- **WHEN** 2 of the 5 files archived in `phone` were moved to `Family`, and the user presses "Open in S3" on `phone`
- **THEN** the list has a link to `data/phone/` and says that 3 of its 5 files are shown here
