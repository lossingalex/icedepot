# archive-page Specification

## Purpose

Defines the archive flow in the local web page: picking a folder, the plan with its cost estimate, the confirmation, the upload with progress and stop, and the result with the safe-to-delete report and the note download. It runs the same core steps and checks as `icedepot archive`.

## Requirements

### Requirement: Archive page
The local web app SHALL serve an archive page at `/archive` with a form that takes a folder path and an optional collection name. The page SHALL state that IceDepot never deletes, moves or trashes local files. When a run is under way, `/archive` SHALL send the user to that run's page.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive` with no run under way
- **THEN** the page shows the folder form and the never-deletes-local-files statement

#### Scenario: Run under way
- **WHEN** the user opens `/archive` while a plan or an upload runs
- **THEN** the server redirects to the run's page

### Requirement: Folder browser
The app SHALL offer its own folder browser at `/archive/browse` that lists the folders and the files inside a folder, starting at the user's home folder, with a link to the parent folder and a button that puts the shown folder in the archive form. Listing SHALL only read names. A path that is not a readable folder SHALL show a message instead of a listing.

#### Scenario: Browse to a folder
- **WHEN** the user opens the folder browser and follows a subfolder link
- **THEN** the page lists that subfolder's own folders and offers to choose it

#### Scenario: Not a folder
- **WHEN** the browser is asked for a path that does not exist
- **THEN** the page says the folder cannot be opened and lists nothing

### Requirement: Native folder dialog on macOS
On macOS the archive page SHALL offer a button that opens the system's folder dialog (`osascript` running `choose folder`, with no shell) and puts the chosen folder in the form. Cancelling the dialog SHALL leave the form as it was. On systems with no native folder dialog for IceDepot (Linux), no such button SHALL be shown and the pick route SHALL answer 404.

#### Scenario: Folder chosen in Finder
- **WHEN** the user on macOS presses the button and chooses a folder
- **THEN** the archive form shows that folder

#### Scenario: Dialog cancelled
- **WHEN** the user cancels the dialog
- **THEN** the form is unchanged and nothing is read

#### Scenario: Linux
- **WHEN** the user opens the archive page on Linux
- **THEN** no folder dialog button is shown

### Requirement: Plan before any upload
Submitting the folder form SHALL start a plan in the background (scan, hash and plan against the local catalog, as `icedepot archive --dry-run` does) and show its progress. When the sign-in is ready, the plan SHALL first sync the catalog with the bucket (specs/catalog-sync), as `icedepot archive` does; a sync that fails or is left for later SHALL be shown as a warning and the plan SHALL go on. Apart from that sync, it SHALL NOT upload or write anything to the bucket or the catalog.

#### Scenario: Plan runs
- **WHEN** the user submits a folder
- **THEN** the page shows the scan and hashing progress, and nothing is uploaded

#### Scenario: Files archived on the other computer
- **WHEN** computer A archived a folder and the user plans a copy of it on computer B's page while signed in
- **THEN** the plan syncs first and shows every file as already archived

### Requirement: Plan page
When the plan is ready, the page SHALL show the files to upload with their size, files already archived, duplicates of archived files, duplicates inside the folder, renamed keys, keys too long, skipped, cloud-only and unreadable files, and the cost estimate in the bucket's region (upload once, storage per month, least storage charge), or why no estimate can be made.

#### Scenario: Plan ready
- **WHEN** the user submits a folder of new photos
- **THEN** the page shows the number and size of files to upload and the cost estimate, and nothing is uploaded

#### Scenario: Folder does not exist
- **WHEN** the user submits a path that is not a folder
- **THEN** the page says why and nothing is read

#### Scenario: Not enough space for cloud-only files
- **WHEN** reading the folder's cloud-only files needs more free space than the disk has
- **THEN** the page says how much space is needed and nothing is read

### Requirement: Confirm before uploading
The plan page SHALL offer one button that starts the upload, naming the number and size of files, the bucket when known, and the estimated cost, and reminding that Deep Archive bills each file for at least 180 days. Without that button press nothing SHALL be uploaded or written to the catalog. A "Start over" button SHALL drop the plan.

#### Scenario: User confirms
- **WHEN** the user presses the upload button on a plan
- **THEN** the upload starts

#### Scenario: User starts over
- **WHEN** the user presses "Start over"
- **THEN** the plan is dropped, nothing is uploaded and the folder form is shown again

### Requirement: Checks before uploading from the page
Before uploading, the page run SHALL check, as `icedepot archive` does, that the user is signed in through the IceDepot role, that the bucket health check finds no problem, and that no other computer holds the archive lock. It SHALL also check that the plan was made for the bucket of that sign-in. When a check fails it SHALL say why and upload nothing.

#### Scenario: Not signed in
- **WHEN** the user confirms a plan without an AWS sign-in
- **THEN** the page says how to sign in and nothing is uploaded

#### Scenario: Bucket locked by another computer
- **WHEN** another computer holds the archive lock
- **THEN** the page names that computer, says how to remove a stale lock, and nothing is uploaded

#### Scenario: Plan made for another bucket
- **WHEN** the plan was made for one bucket and the sign-in at upload uses another
- **THEN** the page names both buckets, says to plan the folder again, and nothing is uploaded

### Requirement: Upload with progress
A confirmed upload SHALL take the archive lock, keep it renewed, write the bucket README when needed, upload and verify the planned files with the same core function as the command line, and release the lock. The page SHALL show progress (files done out of the total, bytes uploaded, the last file) and refresh itself while the run lasts, with no JavaScript. Hashing and uploading SHALL each run inside keep-awake.

#### Scenario: Upload progress
- **WHEN** an upload of ten files is half done
- **THEN** the page shows five of ten files done and refreshes itself

### Requirement: Stop a page run
While a plan or an upload runs, the page SHALL offer a "Stop" button. Stopping a plan SHALL end it and upload nothing. Stopping an upload SHALL end it after the current file: files already verified stay archived with their manifest, and the result SHALL say that archiving the same folder again carries on.

#### Scenario: Stop during upload
- **WHEN** the user presses Stop after three of ten files
- **THEN** the run ends, the three files stay archived and verified, and the page says archiving the folder again carries on

### Requirement: Result on the page
When an upload ends, the page SHALL show the summary: files archived and verified with their size, other paths recorded, files already archived, thumbnails made, files without a thumbnail, renamed files, files not archived with the reason, and the manifest key or why it was not written. It SHALL save a catalog snapshot as the command line does, and say that IceDepot did not delete anything.

#### Scenario: Some files fail
- **WHEN** one file changes during the upload
- **THEN** the page lists it as not archived, left in place, with the reason

### Requirement: Safe-to-delete report on the page
After an upload the page SHALL show the safe-to-delete report built by the same core function as `icedepot report` (whole folder, safe folders, loose files, files to keep with the reason), and a link that downloads the "where did my files go" note as a text file.

#### Scenario: Archive finished
- **WHEN** every file of the folder is archived and verified
- **THEN** the page says the whole folder is safe to delete and offers the note download

#### Scenario: Note download
- **WHEN** the user follows the note link
- **THEN** the browser receives the note as a plain-text attachment, and IceDepot writes no file

### Requirement: One run at a time
The server SHALL run at most one plan or upload at a time. A new plan or upload while one runs SHALL be refused with a message, and the running one SHALL go on.

#### Scenario: Second plan refused
- **WHEN** the user submits another folder while an upload runs
- **THEN** the server refuses it and the upload goes on

### Requirement: Preview choices on the archive form
The archive form SHALL have two boxes, ticked by default: make previews of photos and PDFs, and make video preview clips. Under the first it SHALL offer two sizes, 512 pixels (selected by default) and 1024 pixels, and under the second two lengths at 480p, 5 seconds (selected by default) and 10 seconds. The plan's cost estimate and the upload SHALL follow them. A size or length the form does not offer SHALL be refused with the form shown again.

#### Scenario: Clips unticked
- **WHEN** the user unticks video preview clips and archives a folder with a video
- **THEN** the estimate counts no clip and the video gets no clip

#### Scenario: Larger previews chosen
- **WHEN** the user chooses 1024 pixels and 10 seconds and archives a folder with a photo and a video
- **THEN** the estimate names 1024 px photos and 10-second clips, the photo gets `p1024` and the video `clip480`

### Requirement: Pause and speed limit on the page
While an upload runs, the page SHALL offer a "Pause" button next to "Stop", and once paused SHALL say the upload is paused and offer "Resume" instead. The confirmation step and the running upload SHALL offer a speed limit field in Mbit/s (empty for no limit). A valid value SHALL apply to the run at once; a value that is not a number from 0.1 to 10,000 SHALL leave the limit unchanged and the page SHALL say why. The page SHALL show the limit in force.

#### Scenario: Pause and resume on the page
- **WHEN** the user presses Pause during an upload, then Resume
- **THEN** the page says the upload is paused and shows Resume, and after Resume it shows the progress and Pause again

#### Scenario: Set a limit while uploading
- **WHEN** the user enters 5 in the speed limit field during an upload
- **THEN** the run is limited to 5 Mbit/s and the page shows that limit

#### Scenario: Invalid limit
- **WHEN** the user enters "fast" in the speed limit field
- **THEN** the limit is unchanged and the page says to enter a number of Mbit/s from 0.1 to 10,000

### Requirement: Chunked mode hint on the page
When the cloud-only files of the chosen folder do not fit on the disk, the archive page SHALL fail without reading any file, as before, and SHALL say that `icedepot archive FOLDER --chunked` in a terminal archives the folder a few GB at a time, waiting between chunks while the user frees space.

#### Scenario: Folder too large for the disk
- **WHEN** the user plans a folder whose cloud-only files need more free space than the disk has
- **THEN** the page shows the space needed and free, and the line about `--chunked`

### Requirement: Native folder dialog on Windows
On Windows the archive page SHALL offer a **Choose a folder** button that opens Windows' folder dialog (PowerShell running `System.Windows.Forms.FolderBrowserDialog`, with fixed arguments and no shell, its output read as UTF-8) and puts the chosen folder in the form. Cancelling the dialog, a failure to start it, or no answer within 15 minutes SHALL leave the form as it was.

#### Scenario: Folder chosen on Windows
- **WHEN** the user on Windows presses the button and chooses a folder whose name has accents
- **THEN** the archive form shows that folder with its name unchanged

#### Scenario: Windows dialog cancelled
- **WHEN** the user cancels the Windows dialog
- **THEN** the form is unchanged and nothing is read

### Requirement: Drives in the folder browser on Windows
On Windows the folder browser SHALL also link to each drive of the computer (`C:\`, `D:\`...), so the user can open a folder on another drive. When the drives cannot be read, it SHALL show no drive links and still list the folder.

#### Scenario: Another drive on Windows
- **WHEN** the user on Windows opens the folder browser
- **THEN** the page links to each drive, and following one lists that drive's folders

#### Scenario: Drives cannot be read
- **WHEN** reading the list of drives fails
- **THEN** the page shows the folder without drive links

### Requirement: Tick files in the folder browser
Each file in the folder browser SHALL have a box to tick, and a button SHALL put the ticked files in the archive form. At most 500 files SHALL be shown, with the number left out.

#### Scenario: Tick files
- **WHEN** the user ticks two files and presses the button
- **THEN** the archive form shows the folder and the two files

### Requirement: Archive chosen files from the page
The archive form SHALL take a folder, the path of one file, or a folder with chosen files. With chosen files, the form SHALL list them, let the user untick each one, and link to archiving the whole folder. The plan SHALL then cover only those files. Files that cannot be archived together SHALL show the form again with the reason.

#### Scenario: One file
- **WHEN** the user types the path of a file and asks for the plan
- **THEN** the plan covers only that file, in the collection named after its folder

### Requirement: Native file dialog
On macOS and Windows the archive page SHALL offer a button that opens the system's file dialog, where several files can be chosen, with no shell. The chosen files SHALL be put in the form. Cancelling SHALL leave the form empty. Elsewhere the button SHALL not be shown and its route SHALL answer 404.

#### Scenario: Files chosen in Finder
- **WHEN** the user on macOS presses the button and chooses two files of a folder
- **THEN** the archive form shows the folder and the two files

#### Scenario: Too many files
- **WHEN** the chosen files do not fit in a page address
- **THEN** the page says to choose fewer files or archive the whole folder
