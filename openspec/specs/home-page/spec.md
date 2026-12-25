# home-page Specification

## Purpose

Defines the first page IceDepot serves: a home page that confirms the app runs, shows its version and status, and states the promise that it never deletes local files.

## Requirements

### Requirement: Works without JavaScript
The home page SHALL be fully readable with JavaScript turned off, and SHALL include no inline script. With JavaScript off, the page SHALL load itself again once, waiting for the parts that come from AWS.

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** the home page shows what this computer knows, then all its content

### Requirement: Health endpoint
The server SHALL answer `GET /healthz` (with the token cookie) with status 200 and a JSON body that gives the version, so tests and later pages can check that the server is up.

#### Scenario: Health check
- **WHEN** an authenticated client requests `/healthz`
- **THEN** the response is 200 with `{"status": "ok", "version": "<version>"}`

### Requirement: Links to browse the archive
The home page SHALL link to the library and the folder view.

#### Scenario: Browse links
- **WHEN** the user opens the home page
- **THEN** it links to `/library` and `/browse`

### Requirement: Overview content
The first page SHALL be the overview. From the local records, so also when AWS cannot be reached, it SHALL show how many files are archived, their size, what storing them costs a month when the region's prices are known, the number of folders at the top and since when. It SHALL show the installed version, the pre-alpha status ("not ready for real data yet") and the statement that IceDepot never deletes files on the computer, and link to the archive page.

#### Scenario: Signed out with an archive
- **WHEN** the user opens the overview without a sign-in, on a computer whose catalog lists 74 files
- **THEN** the page shows 74 files, their size and monthly cost, and how to sign in

#### Scenario: First start
- **WHEN** nothing is archived and there is no sign-in
- **THEN** the first steps (specs/in-app-help) lead to the setup page, and still shows the version, the pre-alpha status and the statement on local files

#### Scenario: Catalog that cannot be read
- **WHEN** the local catalog cannot be read
- **THEN** the page says so and does not say that nothing is archived

### Requirement: Files per year
The overview SHALL show the number of files of each year (by capture date, else modified time) as bars with their numbers, each leading to those files in the library. With more than 12 years, the oldest ones SHALL share one bar.

#### Scenario: Open a year
- **WHEN** the user presses the bar of 2019
- **THEN** the library opens with the files of 2019

### Requirement: To do list
The overview SHALL list what waits for the user, each line leading to its page: restored files to download and until when, files on their way back, files in the basket, folders reviewed on the archive page that wait for an answer, folders uploaded since IceDepot started, and uploads of folders on this computer that ended early, with the folder but without choosing it in the form (the run may have been for a few of its files). When nothing waits, it SHALL say so.

#### Scenario: Restored files wait
- **WHEN** 4 files of one request can be downloaded until Saturday
- **THEN** the list shows Ready with 4 files and that day, and leads to the page of that request

#### Scenario: Upload under way
- **WHEN** an upload is running
- **THEN** it is not listed as one that ended early

#### Scenario: Upload of chosen files ended early
- **WHEN** a run for three files of `Downloads` ended early
- **THEN** the overview says to archive the same folder or files again, and its link does not offer the whole folder

#### Scenario: Reviewed folders wait
- **WHEN** two folders of the archive page are reviewed and not agreed to yet
- **THEN** the list says that 2 folders wait for an answer, and leads to the archive page

#### Scenario: Archived folder
- **WHEN** the upload of a folder finished with no file left out, and the folder is still on this computer
- **THEN** the list says when it finished and leads to its page, and does not itself call any file safe to delete

### Requirement: Last runs and health lines
The overview SHALL list the last archive runs and restore requests together, the newest first, and the files archived last with their thumbnails. A run SHALL say how many files it could not archive, and that it was stopped when it was. It SHALL give one line each on the bucket checks, the catalog sync and the audit, leading to that part of the health page.

#### Scenario: All is well
- **WHEN** all 6 checks of the bucket pass
- **THEN** the overview says 6 of 6 bucket checks pass, and the checks themselves are on the health page

#### Scenario: Every file failed
- **WHEN** an upload ends with all of its 3 files failed
- **THEN** its line says that nothing was archived and 3 files were not, not that there was nothing new

### Requirement: Opens before AWS answers
The overview SHALL open without waiting for AWS, with everything the local records hold, and SHALL show that the sign-in and the bucket are being checked. Each of these parts SHALL be filled in by itself when its answer comes. A part that cannot be checked SHALL say so, and one that takes more than 15 seconds SHALL say that AWS takes longer than usual; the rest of the page SHALL stay.

#### Scenario: Slow connection
- **WHEN** the user opens the overview and AWS takes 10 seconds to answer
- **THEN** the page shows the archive's numbers, the last runs and what to do at once, and the sign-in and the bucket line when they are known

#### Scenario: AWS fails half way
- **WHEN** the sign-in is known and the bucket checks fail unexpectedly
- **THEN** the page says that the bucket could not be checked, and keeps the rest

### Requirement: One look at AWS
The overview and the health page SHALL share one look at AWS at a time. An answer with a ready sign-in SHALL be used again for up to a minute; any other answer SHALL NOT be used again when a page is opened.

#### Scenario: Signed in since
- **WHEN** the page said "not signed in" and the user signs in and loads it again
- **THEN** AWS is asked again

### Requirement: Price on the first page
When nothing is archived and the setup is not done, the first page SHALL say what storage costs a month per terabyte, as a range that holds in every region with bundled prices.

#### Scenario: First start
- **WHEN** the user opens IceDepot for the first time, before the setup
- **THEN** the page says that storage costs about $1 to $2 a month per terabyte in most regions

### Requirement: Reminder of an upload that was cut off
The to do list SHALL keep an upload that ended without its last step, for a folder still on this computer, until the same folder is archived again, also when a sync has finished the records of the run meanwhile.

#### Scenario: First page after a power cut
- **WHEN** the power goes in the middle of an upload, and IceDepot is opened again
- **THEN** the sync finishes the records of the run, and the list still says that the upload ended early

#### Scenario: Archived again
- **WHEN** the person then archives the same folder again
- **THEN** the list no longer names it

#### Scenario: Another folder
- **WHEN** the uploads of two folders were cut off, and the person archives one of them again
- **THEN** the list still names the other one

#### Scenario: Photos import
- **WHEN** an Apple Photos import was cut off, and the person starts an import into the same collection, which exports to a new folder
- **THEN** the list no longer names the earlier one

### Requirement: Uploads that did not archive everything
The to do list SHALL name a folder whose upload was stopped and a folder with files that could not be archived, each with a way to go on. It SHALL NOT show such a folder as finished, and SHALL NOT say of any folder that it is archived: files can have been deleted from the archive since.

#### Scenario: Stopped upload
- **WHEN** the upload of `Big` was stopped after 4 of 12 files
- **THEN** the list says that the upload of `Big` was stopped and offers to go on, and has no line to clean up `Big`

#### Scenario: Most files failed
- **WHEN** 28 of 30 files could not be archived
- **THEN** the list offers to try again for the 28 files, and has no line to clean up the folder
