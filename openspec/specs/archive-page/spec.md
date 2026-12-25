# archive-page Specification

## Purpose

Defines the archive flow in the local web page: picking a folder, the plan with its cost estimate, the confirmation, the upload with progress and stop, and the result with the safe-to-delete report and the note download. It runs the same core steps and checks as `icedepot archive`.

## Requirements

### Requirement: Archive page
The local web app SHALL serve an archive page at `/archive` with a form that takes a folder path and an optional collection name. The page SHALL state that IceDepot never deletes, moves or trashes local files. Above the form it SHALL show the folders under review (specs/archive-reviews), when there are any.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive` with an empty list
- **THEN** the page shows the folder form and the never-deletes-local-files statement

#### Scenario: Run under way
- **WHEN** the user opens `/archive` while a plan or an upload runs
- **THEN** the page shows the list with that folder, and the form to add another one

### Requirement: Folder browser
The app SHALL offer its own folder browser at `/archive/browse` that lists the folders and the files inside a folder, starting at the user's home folder, with a link to the parent folder and a button that puts the shown folder in the archive form. Listing SHALL only read names. A path that is not a readable folder SHALL show a message instead of a listing.

#### Scenario: Browse to a folder
- **WHEN** the user opens the folder browser and follows a subfolder link
- **THEN** the page lists that subfolder's own folders and offers to choose it

#### Scenario: Not a folder
- **WHEN** the browser is asked for a path that does not exist
- **THEN** the page says the folder cannot be opened and lists nothing

#### Scenario: A path that no folder can have
- **WHEN** the browser is asked for a path with a null character
- **THEN** the page says the folder cannot be opened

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
Submitting the folder form SHALL start a plan in the background (as `icedepot archive --dry-run` does) and show its progress. When the sign-in is ready, the plan SHALL first sync the catalog with the bucket (specs/catalog-sync), unless an upload is under way; a sync that fails or is left for later SHALL be shown as a warning and the plan SHALL go on. Apart from that sync, it SHALL NOT upload or write anything to the bucket or the catalog.

#### Scenario: Plan runs
- **WHEN** the user submits a folder
- **THEN** the page shows the scan and hashing progress, and nothing is uploaded

#### Scenario: Files archived on the other computer
- **WHEN** computer A archived a folder and the user plans a copy of it on computer B's page while signed in
- **THEN** the plan syncs first and shows every file as already archived

### Requirement: Plan page
When the plan is ready, the page SHALL show the size and number of the files to upload, the files already archived, the copies (of archived files and inside the folder) with their share of the folder by size, and the renamed keys, keys too long, skipped, cloud-only and unreadable files. It SHALL show the cost estimate in the bucket's region (upload once, storage per month, least storage charge), or why no estimate can be made.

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
The plan page SHALL offer one button that starts the upload and names the number of files and the estimated price. Next to it the page SHALL show the size to upload, the bucket when known, and that Deep Archive bills each file for at least 180 days. Without that button press nothing SHALL be uploaded or written to the catalog. A "Remove from the list" button SHALL drop the plan.

#### Scenario: User confirms
- **WHEN** the user presses the upload button on a plan
- **THEN** the upload starts

#### Scenario: User starts over
- **WHEN** the user presses "Remove from the list"
- **THEN** the plan is dropped, nothing is uploaded and the folder form is shown again

### Requirement: Checks before uploading from the page
Before uploading, the page run SHALL check, as `icedepot archive` does, that the user is signed in through the IceDepot role, that the bucket health check finds no problem, and that no other computer holds the archive lock. It SHALL also check that the plan was made for the bucket of that sign-in. When a check fails it SHALL say why and upload nothing.

#### Scenario: Not signed in
- **WHEN** the user confirms a plan without an AWS sign-in
- **THEN** the page says how to sign in and nothing is uploaded

#### Scenario: Bucket locked by another computer
- **WHEN** another computer holds the archive lock
- **THEN** the page names that computer, links to the unlock page for a lock left behind, and nothing is uploaded

#### Scenario: Plan made for another bucket
- **WHEN** the plan was made for one bucket and the sign-in at upload uses another
- **THEN** the page names both buckets, says to plan the folder again, and nothing is uploaded

### Requirement: Upload with progress
A confirmed upload SHALL take the archive lock, keep it renewed, write the bucket README when needed, upload and verify the planned files with the same core function as the command line, and release the lock. The page SHALL show progress (files done out of the total, bytes sent out of the total, the last file) and keep it up to date while the run lasts, with or without JavaScript. Hashing and uploading SHALL each run inside keep-awake.

#### Scenario: Upload progress
- **WHEN** an upload of ten files is half done
- **THEN** the page shows five of ten files done and refreshes itself

### Requirement: Stop a page run
While a plan or an upload runs, the page SHALL offer a button to stop it ("Stop", or "Stop after this file" during an upload). Stopping a plan SHALL end it and upload nothing. Stopping an upload SHALL end it after the current file: files already verified stay archived with their manifest, and the result SHALL say so. A stopped plan or upload SHALL have a button that goes on with the folder, without reading again the files already read.

#### Scenario: Stop during upload
- **WHEN** the user presses Stop after three of ten files
- **THEN** the run ends, the three files stay archived and verified, and the page has a button to go on with the folder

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

### Requirement: Preview choices on the archive form
The archive form SHALL have two boxes, ticked by default: make previews of photos and PDFs, and make video preview clips. Under the first it SHALL offer two sizes, 512 pixels (selected by default) and 1024 pixels, and under the second two lengths at 480p, 5 seconds (selected by default) and 10 seconds. The plan's cost estimate and the upload SHALL follow them. A size or length the form does not offer SHALL be refused with the form shown again.

#### Scenario: Clips unticked
- **WHEN** the user unticks video preview clips and archives a folder with a video
- **THEN** the estimate counts no clip and the video gets no clip

#### Scenario: Larger previews chosen
- **WHEN** the user chooses 1024 pixels and 10 seconds and archives a folder with a photo and a video
- **THEN** the estimate names 1024 px photos and 10-second clips, the photo gets `p1024` and the video `clip480`

### Requirement: Pause and speed limit on the page
While an upload runs, the page SHALL offer "Pause", and once paused SHALL say so and offer "Resume". The confirmation step and the running upload SHALL offer a speed limit field in Mbit/s (empty for no limit). A valid value SHALL apply at once, and to every upload until IceDepot stops; one that is not from 0.1 to 10,000 SHALL change nothing and the page SHALL say why. The page SHALL show the limit in force.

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
The archive form SHALL take a folder, the path of one file, or a folder with chosen files. With chosen files, the form SHALL list them, let the user untick each one, and link to archiving the whole folder. The plan SHALL then cover only those files; with every file unticked, no plan SHALL be made and the form SHALL ask to tick at least one file or to archive the whole folder. Files that cannot be archived together SHALL show the form again with the reason.

#### Scenario: One file
- **WHEN** the user types the path of a file and asks for the plan
- **THEN** the plan covers only that file, in the collection named after its folder

#### Scenario: Every file unticked
- **WHEN** the user unticks all the chosen files and asks for the plan
- **THEN** no plan is made, and the form lists the files again and says to tick at least one file or archive the whole folder

### Requirement: Native file dialog
On macOS and Windows the archive page SHALL offer a button that opens the system's file dialog, where several files can be chosen, with no shell. The chosen files SHALL be put in the form. Cancelling SHALL leave the page as it is. Elsewhere the button SHALL not be shown and its route SHALL answer 404.

#### Scenario: Files chosen in Finder
- **WHEN** the user on macOS presses the button and chooses two files of a folder
- **THEN** the archive form shows the folder and the two files

#### Scenario: Too many files
- **WHEN** the chosen files do not fit in a page address
- **THEN** the page says to choose fewer files or archive the whole folder

### Requirement: Four steps
The archive pages SHALL show where the user is among four steps: Choose, Review, Upload and Clean up. The current step SHALL be marked for screen readers too, and the steps behind SHALL be marked as done. Each step SHALL have one main button.

#### Scenario: Plan ready
- **WHEN** a plan is ready
- **THEN** the page marks Review as the current step and Choose as done

### Requirement: Folders archived before
The archive page SHALL list up to five folders of the last archived bucket that were archived before, the latest first, each with a link that puts it in the form. It SHALL list only folders that are still on this computer, and SHALL NOT look at a path that can name another computer: a network share, on Windows any path without a drive letter, and on macOS and Linux the folders `/net` and `/Network`, also when a link leads there. The list SHALL only be shown while no folder is chosen.

#### Scenario: Archive a folder again
- **WHEN** a folder was archived and is still on this computer
- **THEN** the archive page lists it, and its link opens the form with that folder

#### Scenario: Folder of another computer
- **WHEN** the catalog holds a run of a folder that is not on this computer, or on a network share
- **THEN** the page does not list it, and does not contact the share

#### Scenario: Link to a network folder
- **WHEN** the catalog names `/Volumes/Macintosh HD/net/server/share` and `/Volumes/Macintosh HD` is a link to `/`
- **THEN** the folder is not listed, and nothing under `/net` is looked at

### Requirement: Live progress
With JavaScript on, only the moving part of a run's page, the folders of the list at its top and the run shown in the frame SHALL be replaced, every 2 seconds, and the whole page SHALL load again when the run reaches another step or ends. With JavaScript off, the page SHALL reload itself every 2 seconds while the run lasts. The script SHALL be served by IceDepot and SHALL be loaded only while a run, or another folder of the list, is under way.

#### Scenario: Typing during an upload
- **WHEN** the user types a speed limit while the progress moves
- **THEN** the field keeps what was typed

#### Scenario: Upload ends
- **WHEN** the upload ends while its page is open
- **THEN** the page shows the Clean up step without a click

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** the page reloads itself until the run ends

### Requirement: Time left
While an upload runs, the page SHALL show the bytes sent, including the part of the current file already sent, and a rough time left worked out from the speed since the upload started, without the pauses. It SHALL show no time left in the first 10 seconds, before 1% is sent, and while paused.

#### Scenario: One large file
- **WHEN** half of a 10 GB file is sent
- **THEN** the page shows about 5 GB sent and the time left

#### Scenario: After a pause
- **WHEN** the user pauses for an hour and resumes
- **THEN** the time left does not count that hour

### Requirement: Show the archived folder
On macOS and Windows, when files are safe to delete, the page SHALL offer a button that shows the run's folder in the Finder or in File Explorer. The folder SHALL come from the run, never from the browser, and only a folder SHALL be opened. IceDepot SHALL change nothing in it. When it cannot be shown, the page SHALL say so. On other systems there SHALL be no such button and its route SHALL answer 404.

#### Scenario: Show in Finder
- **WHEN** the user on macOS presses the button after an upload
- **THEN** the Finder shows the archived folder and no file is changed

#### Scenario: Folder moved
- **WHEN** the folder is no longer in the same place
- **THEN** nothing is opened and the page says the folder could not be shown

### Requirement: Drop a folder on the page
On macOS the Choose step SHALL take a folder, or files of one folder, dropped anywhere on the page, and put it in the form with its full path, as the native dialogs do. Without JavaScript the page SHALL not mention dropping. On other systems the page SHALL not offer it and its route SHALL answer 404.

#### Scenario: Folder dropped from the Finder
- **WHEN** the user on macOS drops the folder `2019` on the page
- **THEN** the archive form shows the full path of that folder, and nothing is read or uploaded yet

#### Scenario: Files dropped
- **WHEN** the user drops two files of one folder
- **THEN** the archive form shows their folder and the two files

#### Scenario: Linux
- **WHEN** the user opens the archive page on Linux
- **THEN** the page does not offer to drop a folder

### Requirement: Only a certain match is dropped
The path of a dropped item SHALL come from the system's record of the last drag. It SHALL be used only when the browser and the system name the same items, each dropped file has the size and modified time the browser saw, and each dropped folder holds the names the browser saw in it and no other; otherwise nothing SHALL be chosen, and the page SHALL say so and offer the other ways to choose. A Finder alias SHALL be refused.

#### Scenario: Another folder of the same name
- **WHEN** the system's last drag is a folder of the same name that does not hold what the browser saw
- **THEN** nothing is chosen, and the page asks to choose the folder with the buttons or to type its path

#### Scenario: Another photo of the same name
- **WHEN** the system's last drag is another `IMG_0001.jpg`, of another size or date
- **THEN** nothing is chosen, and the page asks to choose the file another way

#### Scenario: Finder alias
- **WHEN** the user drops a Finder alias of a folder
- **THEN** nothing is chosen, and the page says to drop the original

### Requirement: What a drop compares
Links and hidden files, which browsers may leave out, SHALL NOT count, and for a folder with more than 2,000 names only the first ones the browser sent SHALL be compared. Matching SHALL read names, sizes and times, and at most the first bytes of a dropped file that is on this computer.

#### Scenario: Hidden files
- **WHEN** the dropped folder holds `.DS_Store` and the browser does not name it
- **THEN** the folder is still found

### Requirement: Lock of a run that is over
When a page run could not give its archive lock back, its page SHALL say so and SHALL link to the unlock page, in case the archive is still locked.

#### Scenario: Release refused
- **WHEN** an upload ends and S3 refuses to write `icedepot.json`
- **THEN** the run page shows what was archived, says that the lock could not be given back, and links to the unlock page

### Requirement: Safe to delete is checked again
The report SHALL be made again, from the folder and the catalog as they are, after a look at the archive (catalog-sync), each time the page or the note is opened, and the page SHALL say when the files were checked. What the run read of a file SHALL count as long as its size and modified time are the same. When that cannot be done, or the folder is gone, nothing SHALL be called safe.

#### Scenario: A file changed after the upload
- **WHEN** a file of the folder is changed, or a new one added, and the page is opened again
- **THEN** that file is listed as one to keep, and the folder is not called safe to delete

#### Scenario: Deleted from the archive
- **WHEN** an archived copy is deleted from the archive and the page is opened again
- **THEN** the file on this computer is listed as not archived, and is not in the note

#### Scenario: An edit that kept its date
- **WHEN** a file was edited in place with its size and date kept, the review found the change, and its upload failed or was stopped
- **THEN** the page and the note do not call that file safe

#### Scenario: Folder that cannot be read
- **WHEN** the folder is on a network share that went away, or its permission was taken back
- **THEN** the page opens and says that IceDepot could not check it now

#### Scenario: Folder gone
- **WHEN** the user deleted the folder and opens the page again
- **THEN** the page says that the folder is not on this computer any more, and leads to its files in the library

#### Scenario: Not synced
- **WHEN** the archive cannot be reached when the page is opened
- **THEN** the page says that the files were not checked against the archive just now, and how old its catalog is

### Requirement: Collection name in sight
The part of the archive form with the collection name and the preview choices SHALL be open when the page opens.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive`
- **THEN** the collection name field is shown without a click

### Requirement: Suggested collection names
The collection name field SHALL suggest, sorted by name, the collections of the last archived bucket as the Folders page shows them, whether the user typed their name or it came from the folder, and the collections of the folders under review. The user SHALL be able to pick one or to type a new name. Names that cannot be a collection name SHALL be left out. The names SHALL come from this computer only, without an AWS call, and when the catalog cannot be read the form SHALL still open.

#### Scenario: Reuse a collection
- **WHEN** the folder `2019` was archived with no name typed, another one was archived as `Family`, and the user opens the archive page
- **THEN** the field suggests `2019` and `Family`, and a folder archived with `Family` picked goes to that collection

#### Scenario: New collection
- **WHEN** the user types a name that is not in the list
- **THEN** the files go to a new collection of that name

#### Scenario: Folder still under review
- **WHEN** a folder under review is to go to the collection `Trips`, and nothing was uploaded yet
- **THEN** the field suggests `Trips` for the next folder

#### Scenario: Catalog that cannot be read
- **WHEN** the local catalog cannot be opened
- **THEN** the archive page opens, without the names of the archive

#### Scenario: After sorting
- **WHEN** every file of the collection `DCIM` was moved to `Family`
- **THEN** the field suggests `Family` and not `DCIM`

### Requirement: Only real collections are suggested
The names a browser remembers from earlier forms SHALL NOT be mixed with the suggested collections.

#### Scenario: A misspelled name
- **WHEN** the user once sent the form with `Famly`, removed the folder from the list, and types `Fam` again
- **THEN** the field suggests `Family` and not `Famly`

### Requirement: The form is kept while a folder is chosen
Choosing a folder or files with the system's dialogs, by dropping them, or in the folder browser SHALL keep the collection name and the preview choices already in the form, also when the choice is refused. Cancelling a dialog SHALL leave the page as it is.

#### Scenario: Name first, folder next
- **WHEN** the user types the collection name `Trips`, then chooses a folder in the Finder
- **THEN** the form shows that folder and `Trips`

#### Scenario: Dialog cancelled after typing
- **WHEN** the user types a name, opens the folder dialog and cancels it
- **THEN** the name is still in the form

### Requirement: Collection names are checked in the form
A typed name that cannot be a collection name SHALL show the form again with the rules for a name, and the folder SHALL NOT be added to the list.

#### Scenario: Name with a slash
- **WHEN** the user types `2019/summer` as the collection name
- **THEN** the form says that the name cannot be used and why, and nothing is read

### Requirement: A folder archived before keeps its collection
The link of a folder archived before SHALL also fill in the collection that folder went to last. That name SHALL NOT follow when another folder is dropped on the page.

#### Scenario: New files of a named folder
- **WHEN** the folder `phone` was archived as `Family`, and the user follows its link under "Archived before"
- **THEN** the form shows the folder and `Family`, and its new files go to `Family`

#### Scenario: Another folder dropped after all
- **WHEN** the user follows the link of `phone`, which fills in `Family`, and then drops the folder `Alps` on the page
- **THEN** the form shows `Alps` with no collection name

### Requirement: The folder's own name is no other choice
A typed or picked name that is the folder's own name SHALL count as no name, so the folder is not listed or read a second time.

#### Scenario: Archived before, still in the list
- **WHEN** the folder `2019` was archived with no name typed and is still in the list, and the user takes it from "Archived before"
- **THEN** the list shows `2019` once

### Requirement: The list at the top of a folder's page
When the list holds more than one folder, the page of a folder SHALL show at its top how many folders the list has and how many are in each state, and up to four folders, this one and those next to it in the list, each with its name, its state in a word and, while it is read or uploaded, how far it is in percent. Each SHALL link to its page, and the current one SHALL be marked for screen readers too.

#### Scenario: Two folders read at once
- **WHEN** `2016` and `2017` are read and the user opens the page of `2016`
- **THEN** the top says "2 folders, all reading", shows both with their percent, and `2017` opens with one click

#### Scenario: Long list
- **WHEN** the list has eight folders and the user opens the sixth
- **THEN** the top counts all eight by state and shows four of them, the sixth among them

#### Scenario: Only one folder
- **WHEN** the list has one folder
- **THEN** the top shows no list, only the way back and the button to add a folder

### Requirement: The list at the top moves
The list at the top of a folder's page SHALL move without a click while a folder of the list is under way, also when the folder of the page is not, and SHALL keep the keyboard focus. When the folder of the page itself got to another step or has another review, the whole page SHALL load again, so its parts never contradict each other. Without JavaScript, a page that does not reload itself SHALL have a link to refresh it.

#### Scenario: Reviewed folder while another one is read
- **WHEN** the user looks at the cost of a folder while another one is read
- **THEN** the state of the other one moves, and a speed limit being typed stays

#### Scenario: Agreed to in another tab
- **WHEN** a reviewed folder is open in one tab and its upload button is pressed in another
- **THEN** the first tab shows the upload too, and no upload button any more

### Requirement: Folders of the same name can be told apart
When folders of the list have the same name, the top of a folder's page SHALL say for each what tells it apart: the end of its path, as short as no other one shares it, or how many of its files were chosen.

#### Scenario: Two copies of a year
- **WHEN** the list has `2016` of iCloud Drive and `2016` of Google Drive
- **THEN** each shows its place under its name

#### Scenario: Two people in two clouds
- **WHEN** the list has `2016` of Alex and of Family, each in iCloud Drive and in Google Drive
- **THEN** the four places are all different, such as "in iCloud Drive/Alex"

### Requirement: Rules on the archive pages
The archive form SHALL name the user's rules of files to leave out (specs/leave-out-rules), when there are any and no single files are chosen, with a link to change them. The review of a folder SHALL say how many files the rules leave out and their total size, and list each one with the rule.

#### Scenario: A rule made long ago
- **WHEN** the user leaves out videos and opens the archive form
- **THEN** the form says that videos are left out and links to the Settings page
