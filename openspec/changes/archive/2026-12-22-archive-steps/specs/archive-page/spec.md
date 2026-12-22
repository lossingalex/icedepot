## ADDED Requirements

### Requirement: Four steps
The archive pages SHALL show where the user is among four steps: Choose, Review, Upload and Clean up. The current step SHALL be marked for screen readers too, and the steps behind SHALL be marked as done. Each step SHALL have one main button.

#### Scenario: Plan ready
- **WHEN** a plan is ready
- **THEN** the page marks Review as the current step and Choose as done

### Requirement: Folders archived before
The archive page SHALL list up to five folders of the last archived bucket that were archived before, the latest first, each with a link that puts it in the form. It SHALL list only folders that are still on this computer, and SHALL NOT look at network paths. The list SHALL only be shown while no folder is chosen.

#### Scenario: Archive a folder again
- **WHEN** a folder was archived and is still on this computer
- **THEN** the archive page lists it, and its link opens the form with that folder

#### Scenario: Folder of another computer
- **WHEN** the catalog holds a run of a folder that is not on this computer, or on a network share
- **THEN** the page does not list it, and does not contact the share

### Requirement: Live progress
With JavaScript on, only the moving part of a run's page and the run shown in the frame SHALL be replaced every 2 seconds, and the whole page SHALL load again when the run reaches another step or ends. With JavaScript off, the page SHALL reload itself every 2 seconds while the run lasts. The script SHALL be served by IceDepot and SHALL be loaded only while a run is under way.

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

## MODIFIED Requirements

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
The plan page SHALL offer one button that starts the upload and names the number of files and the estimated price. Next to it the page SHALL show the size to upload, the bucket when known, and that Deep Archive bills each file for at least 180 days. Without that button press nothing SHALL be uploaded or written to the catalog. A "Start over" button SHALL drop the plan.

#### Scenario: User confirms
- **WHEN** the user presses the upload button on a plan
- **THEN** the upload starts

#### Scenario: User starts over
- **WHEN** the user presses "Start over"
- **THEN** the plan is dropped, nothing is uploaded and the folder form is shown again

### Requirement: Upload with progress
A confirmed upload SHALL take the archive lock, keep it renewed, write the bucket README when needed, upload and verify the planned files with the same core function as the command line, and release the lock. The page SHALL show progress (files done out of the total, bytes sent out of the total, the last file) and keep it up to date while the run lasts, with or without JavaScript. Hashing and uploading SHALL each run inside keep-awake.

#### Scenario: Upload progress
- **WHEN** an upload of ten files is half done
- **THEN** the page shows five of ten files done and refreshes itself

### Requirement: Stop a page run
While a plan or an upload runs, the page SHALL offer a button to stop it ("Stop", or "Stop after this file" during an upload). Stopping a plan SHALL end it and upload nothing. Stopping an upload SHALL end it after the current file: files already verified stay archived with their manifest, and the result SHALL say that archiving the same folder again carries on.

#### Scenario: Stop during upload
- **WHEN** the user presses Stop after three of ten files
- **THEN** the run ends, the three files stay archived and verified, and the page says archiving the folder again carries on
