# archive-browsing Specification Delta

## ADDED Requirements

### Requirement: Folders can be ticked
Each folder in the content of a folder page SHALL have a tick box like a file's, in both displays and on the first page, also when it is empty. Folders and files SHALL be tickable together, and Shift with a click SHALL tick every folder and file between two. The folders of the tree SHALL NOT have one. Adding to the restore basket, "Move to…" and "Delete…" SHALL take all that is ticked, a folder with everything in it. They SHALL work without JavaScript.

#### Scenario: Two folders and a file
- **WHEN** the user ticks the folders `Samui` and `Alps` and the file `notes.txt`, and presses "Move to…"
- **THEN** the page names the three, and the move brings all of them to the folder chosen

#### Scenario: Folders at the top
- **WHEN** the user ticks two folders on the first page of Folders
- **THEN** the bar shows "2 folders" with their size, and its buttons work on both

## MODIFIED Requirements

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
