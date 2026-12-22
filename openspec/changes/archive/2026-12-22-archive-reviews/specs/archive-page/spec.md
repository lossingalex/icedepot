## MODIFIED Requirements

### Requirement: Archive page
The local web app SHALL serve an archive page at `/archive` with a form that takes a folder path and an optional collection name. The page SHALL state that IceDepot never deletes, moves or trashes local files. Above the form it SHALL show the folders under review (specs/archive-reviews), when there are any.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive` with an empty list
- **THEN** the page shows the folder form and the never-deletes-local-files statement

#### Scenario: Run under way
- **WHEN** the user opens `/archive` while a plan or an upload runs
- **THEN** the page shows the list with that folder, and the form to add another one

### Requirement: Plan before any upload
Submitting the folder form SHALL start a plan in the background (as `icedepot archive --dry-run` does) and show its progress. When the sign-in is ready, the plan SHALL first sync the catalog with the bucket (specs/catalog-sync), unless an upload is under way; a sync that fails or is left for later SHALL be shown as a warning and the plan SHALL go on. Apart from that sync, it SHALL NOT upload or write anything to the bucket or the catalog.

#### Scenario: Plan runs
- **WHEN** the user submits a folder
- **THEN** the page shows the scan and hashing progress, and nothing is uploaded

#### Scenario: Files archived on the other computer
- **WHEN** computer A archived a folder and the user plans a copy of it on computer B's page while signed in
- **THEN** the plan syncs first and shows every file as already archived

### Requirement: Confirm before uploading
The plan page SHALL offer one button that starts the upload and names the number of files and the estimated price. Next to it the page SHALL show the size to upload, the bucket when known, and that Deep Archive bills each file for at least 180 days. Without that button press nothing SHALL be uploaded or written to the catalog. A "Remove from the list" button SHALL drop the plan.

#### Scenario: User confirms
- **WHEN** the user presses the upload button on a plan
- **THEN** the upload starts

#### Scenario: User starts over
- **WHEN** the user presses "Remove from the list"
- **THEN** the plan is dropped, nothing is uploaded and the folder form is shown again

### Requirement: Stop a page run
While a plan or an upload runs, the page SHALL offer a button to stop it ("Stop", or "Stop after this file" during an upload). Stopping a plan SHALL end it and upload nothing. Stopping an upload SHALL end it after the current file: files already verified stay archived with their manifest, and the result SHALL say so. A stopped plan or upload SHALL have a button that goes on with the folder, without reading again the files already read.

#### Scenario: Stop during upload
- **WHEN** the user presses Stop after three of ten files
- **THEN** the run ends, the three files stay archived and verified, and the page has a button to go on with the folder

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

### Requirement: Lock of a run that is over
When a page run could not give its archive lock back, its page SHALL say so and SHALL link to the unlock page, in case the archive is still locked.

#### Scenario: Release refused
- **WHEN** an upload ends and S3 refuses to write `icedepot.json`
- **THEN** the run page shows what was archived, says that the lock could not be given back, and links to the unlock page

## REMOVED Requirements

### Requirement: One run at a time
**Reason**: Folders are now added to a list at any time. "Uploads one after the other" in specs/archive-reviews keeps one writer at a time.
**Migration**: None.
