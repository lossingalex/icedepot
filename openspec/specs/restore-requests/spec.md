# restore-requests Specification

## Purpose

Defines the restore basket and how IceDepot gets archived files back from Deep Archive: filling the basket from the command line and the browse pages, showing the cost and time before a request, writing the basket file and requesting the restores, and following each file until it is ready or its temporary copy expires, without changing archived originals.

## Requirements

### Requirement: Restore basket
IceDepot SHALL keep one open restore basket per bucket in `restores.sqlite` in the app data folder, apart from the catalog. Only files recorded as verified in that bucket SHALL be added, each at most once. A basket SHALL hold at most 1,000 files; files beyond that SHALL not be added and the count left out SHALL be reported. Files SHALL be removable one by one, and the basket emptied. Filling or emptying a basket SHALL make no AWS call and SHALL not change the catalog.

#### Scenario: Add by key
- **WHEN** the user adds the key of a verified file of the current bucket
- **THEN** the basket holds it once, even when it is added a second time

#### Scenario: File not archived here
- **WHEN** the user adds a key that is not verified in the current bucket
- **THEN** it is not added and is reported as not archived in this bucket

#### Scenario: Full basket
- **WHEN** the basket holds 999 files and the user adds 3 more
- **THEN** one is added and two are reported as left out

### Requirement: Fill the basket by folder, month or search
IceDepot SHALL add in one step every verified file of the current bucket under a folder of the archive (subfolders included), every file of a month of the timeline, or every file a search with its words and filters finds.

#### Scenario: Whole folder
- **WHEN** the user adds the folder `photos/2019`, which holds 3 files and a subfolder with 2 files
- **THEN** the basket holds those 5 files

#### Scenario: Search results
- **WHEN** the user adds the files found by a search for videos of 2019
- **THEN** the basket holds exactly the files that search finds

### Requirement: Restore estimate before a request
Before a basket is requested, IceDepot SHALL show its file count, total size, tier, number of days, estimated cost (with the price file's date and region) and the time by which the files should be ready: 48 hours after the request for Bulk, 12 hours for Standard. Bulk SHALL be the default tier and 7 days the default number of days; the days SHALL be between 1 and 30. A region without rates SHALL get no estimate and the request SHALL still be possible after confirmation.

#### Scenario: Default tier
- **WHEN** the user looks at a basket without choosing a tier
- **THEN** the estimate is for Bulk and 7 days, ready within 48 hours

#### Scenario: Days out of range
- **WHEN** the user asks for 45 days
- **THEN** it fails with a message that gives the allowed range, and nothing is requested

### Requirement: Restore request
Requesting a basket SHALL first write the basket file `_restores/<basket-id>.json` (basket id, keys, tier, days, request time, file count and size) without ever replacing an existing object, then send one `RestoreObject` with the tier and days for each file not requested yet. The basket id SHALL be the request time in UTC and six random hex digits. Nothing under `data/` SHALL be written, replaced or deleted.

#### Scenario: Bulk request
- **WHEN** a basket of 3 archived files is requested with Bulk and 7 days
- **THEN** `_restores/<id>.json` lists the 3 keys, S3 receives 3 restore requests with the tier `Bulk` and 7 days, and the 3 files are recorded as requested

### Requirement: Answers to a restore request
Each file SHALL be recorded as requested, ready (already restored, or needing no restore) or failed with S3's reason. The basket SHALL then be closed and a new empty one used for later additions. Running the request again SHALL send only the files not requested yet or failed, and SHALL find its basket file already in the bucket without error.

#### Scenario: One file refused
- **WHEN** one of the files is no longer in the bucket
- **THEN** that file is recorded as failed with the reason, the other files are requested, and a second request sends only that file

#### Scenario: Already restored
- **WHEN** a file of the basket already has a restored copy
- **THEN** it is recorded as ready

### Requirement: Confirmation before a request
Requests cost money, so the command line SHALL show the estimate and ask for confirmation before any restore request, and SHALL accept `--yes` to skip the question. The web page SHALL show the estimate, and the button that sends the request SHALL name its price; pressing it is the confirmation. Without a sign-in nothing SHALL be requested.

#### Scenario: User says no
- **WHEN** the user answers no to the question
- **THEN** no basket file is written and no restore is requested

#### Scenario: Button on the page
- **WHEN** the estimate for Bulk is $0.42
- **THEN** the button for Bulk reads "Request restore for $0.42"

### Requirement: Restore status
For a requested basket, IceDepot SHALL ask S3 (HeadObject) where each file stands and record it: in progress, ready with the time its copy expires, expired (no restored copy any more after it was ready or after its expiry), or failed when the file is not in the bucket. Showing the recorded status without asking S3 SHALL also be possible.

#### Scenario: In progress
- **WHEN** S3 answers `ongoing-request="true"` for every file
- **THEN** the basket is shown as waiting, with its ready-by time

### Requirement: Basket status summary
A basket's status SHALL show the count of files in each state, the overall state (waiting, partly ready, ready, expired, or some failed), the time by which the files should be ready and the earliest expiry.

#### Scenario: Ready
- **WHEN** S3 answers `ongoing-request="false"` with an expiry date for every file
- **THEN** the basket is shown as ready, with the earliest expiry

### Requirement: Restore commands
`icedepot restore` SHALL offer: `add` (keys, `--folder PATH`, `--month YYYY-MM`, or `--search WORDS` with the search filters), `remove` (keys), `clear`, `show` (the basket and its estimate, with `--tier` and `--days`), `request` (`--tier`, `--days`, `--yes`), `status` (one basket or every requested basket; `--offline` shows the recorded status) and `list` (requested baskets). Commands that only change or show the basket SHALL make no AWS call.

#### Scenario: Show without sign-in
- **WHEN** the user runs `icedepot restore show` while not signed in
- **THEN** the basket and its estimate are shown

### Requirement: Restore page
The local web server SHALL serve a Restore page with the open basket (files with their pictures, total size, remove buttons, empty button), the number of days to keep the copy, and for Bulk and Standard the time the files should be ready, the estimated cost with its parts, and a request button. It SHALL list the requested baskets with their recorded state. Every form SHALL carry the CSRF token.

#### Scenario: Request from the page
- **WHEN** the user presses the Bulk button for a basket of 2 files on the Restore page
- **THEN** both files are requested and the browser is sent to the page of that basket

#### Scenario: Form without token
- **WHEN** a form is sent without the CSRF token
- **THEN** it is refused and nothing changes

### Requirement: Ready markers for the restore email
After a request, IceDepot SHALL write the email function's marker `_restores/<basket-id>/ready/<SHA-256 hex of the key>` (empty, S3 Standard, only if absent) for each file S3 answered as already restored or not in an archive storage class, because S3 sends no restore event for those files. A refused marker SHALL not stop the request: it is logged, and the command line says that the basket may get no email.

#### Scenario: Already restored file marked
- **WHEN** one file of a two-file basket already has a restored copy when the basket is requested
- **THEN** that file's marker is written, the other file gets none, and nothing under `data/` changes

#### Scenario: Marker refused
- **WHEN** S3 refuses the marker of a file already restored
- **THEN** the request still records every file, and `icedepot restore request` says the basket may get no email

### Requirement: A refused status check keeps the record
When S3 refuses a file's status check for another reason than the file not being in the bucket (an expired sign-in, throttling), IceDepot SHALL keep what was recorded for that file, with a note that it was not checked, as it does when S3 cannot be reached. Only "not found" SHALL mark the file failed.

#### Scenario: Check refused
- **WHEN** a basket's files are recorded as ready and the next check is refused because the sign-in ran out
- **THEN** the files stay ready with their expiry time, each with a note that it was not checked

### Requirement: Basket file left by a stopped request
When the open basket is requested and a basket file with its id is already in the bucket (written by a request that stopped before the basket was marked requested on this computer), IceDepot SHALL give the basket a new id and write its basket file under that id, so the basket file always lists the files of the request.

#### Scenario: Request stopped after the basket file
- **WHEN** a request wrote the basket file of the open basket and stopped, then a file is added and the basket is requested again
- **THEN** the basket is requested under a new id whose basket file lists every file of the basket

### Requirement: Live Photo parts restored together
Adding a file to the restore basket SHALL also add the other part of its Live Photo, as defined in archive-browsing, when that part is verified in the same bucket.

#### Scenario: Add the still
- **WHEN** the user adds `IMG_0001.HEIC` and its Live Photo video `IMG_0001.MOV` is archived
- **THEN** both files are in the basket

### Requirement: The price shown is for the files requested
The request form of the Restore page SHALL say which files its price was worked out for. When the open basket holds other files at the time of the request, nothing SHALL be requested, and the page SHALL say so and show the files and the price again. The days requested SHALL be those of the price shown.

#### Scenario: File added in another tab
- **WHEN** the user adds a file in another tab after the Restore page showed a price, then presses the button of that page
- **THEN** nothing is requested, and the page shows the new basket and price

### Requirement: Named requests
The pages SHALL call a requested basket by what it holds, such as "4 files from Family photos" or the name of its only file, and SHALL show its dates in words. The id and the basket file SHALL stay available on its page.

#### Scenario: Files of one collection
- **WHEN** a request holds 4 files of the folder Family photos
- **THEN** its page is titled "4 files from Family photos"

### Requirement: Page of a request
Each requested basket SHALL have its own page with each file's state, and a button that checks the status with S3.

#### Scenario: Check now
- **WHEN** the user presses "Check with S3 now" and S3 has restored every file
- **THEN** the page shows every file as ready

### Requirement: Steps of a request
The page of a request SHALL show four steps, Requested, Restoring, Ready and Downloaded, with the time it should be ready or until when it can be downloaded, and one thing to do next. Each file SHALL count once, at its furthest step: a file downloaded and verified stays downloaded after its restored copy ends. The Restore page SHALL show requests that are ready to download first.

#### Scenario: Ready
- **WHEN** S3 has restored every file
- **THEN** the page marks Ready, says until when, and offers the download

#### Scenario: Copy ended after the download
- **WHEN** every file was downloaded and verified and the restored copies end
- **THEN** the page still says that all files are downloaded

### Requirement: Restore again
When restored copies ended before they were downloaded, or S3 refused to restore files, the page of the request SHALL offer to put those files back in the open basket. Only files that are still archived SHALL be offered, and the page SHALL say how many are not in the archive any more. This SHALL request nothing.

#### Scenario: Copy ended
- **WHEN** the restored copies of 2 files ended and the user presses the button
- **THEN** the 2 files are in the open basket, the Restore page shows the price, and nothing is requested

#### Scenario: Deleted meanwhile
- **WHEN** S3 refused 2 files, and one of them was deleted from the archive since
- **THEN** the page offers to put 1 file back, and says that 1 file is not in the archive any more

### Requirement: Ticked files are the files shown
The tick boxes of the grids and the button of a file's page SHALL name each file by its key, SHA-256 and size. A file no longer recorded with that content SHALL NOT be added to the restore basket.

#### Scenario: Sync while files are ticked
- **WHEN** the user ticks `a.jpg`, a sync then gives its catalog id to `b.jpg`, and the user adds the ticked files
- **THEN** the basket holds `a.jpg` and not `b.jpg`

### Requirement: Folders of a basket
A file SHALL go into the basket with the place where it is shown at that moment, and SHALL be downloaded there. Moving it later SHALL NOT change a basket that holds it already.

#### Scenario: Moved after the request
- **WHEN** the restore of `Family/a.jpg` is requested, then the file is moved to `Trips/a.jpg`
- **THEN** the download of that restore saves it as `Family/a.jpg`

### Requirement: Files that left the archive leave the basket
A file that this computer deletes from the archive SHALL leave the open basket at once. Files deleted on another computer SHALL leave it when the basket is opened or requested after a sync, and IceDepot SHALL say how many. A catalog that knows nothing of the bucket SHALL take nothing out.

#### Scenario: Deleted here
- **WHEN** a file in the basket is deleted from the archive on this computer
- **THEN** it is no longer in the basket

#### Scenario: Deleted on another computer
- **WHEN** a sync brings the delete of 2 files that are in the basket, and the user opens the Restore page
- **THEN** the page says that 2 files were taken out because they are not in the archive any more, and the price is for the others

### Requirement: A refused file does not hold back the email
When S3 will restore some files of a basket and the request of others failed, IceDepot SHALL write the marker for the failed ones too, or the email would wait for them for ever. Before such a file is requested again, its marker SHALL be removed. When S3 then starts to restore one, the `.sent` file of the basket SHALL be removed too, so an email comes for it. The basket file SHALL be written only once.

#### Scenario: One file fails
- **WHEN** S3 refuses the restore of one file of a three-file basket
- **THEN** that file's marker is written, and the email comes when the other two are restored

#### Scenario: Asked for again
- **WHEN** the user requests the refused file once more
- **THEN** its marker is removed first, so the email waits for it

#### Scenario: After the first email
- **WHEN** the email for the other files was sent, and S3 accepts the refused file at the second request
- **THEN** a second email comes when that file is ready

#### Scenario: Already there
- **WHEN** S3 has the refused file at once at the second request
- **THEN** the `.sent` file stays, and no email comes for that basket again

### Requirement: Several folders into the basket
The user SHALL be able to add several folders and files in one step. A file that is in it twice SHALL be added once. When not every file fits, the page SHALL say how many were added and how many did not fit.

#### Scenario: Two folders and a file
- **WHEN** the user ticks two folders with 3 and 2 files and one more file, and adds them
- **THEN** the basket holds the 6 files, and the page says "6 files added to the restore basket"

#### Scenario: Basket full
- **WHEN** the basket is empty and the user adds folders with 1,200 files together
- **THEN** the page says that 1,000 files were added, that 200 did not fit, and what to do about it

### Requirement: The rest of a folder in the next basket
When whole folders, a month or a search are added, IceDepot SHALL leave out the files that are already being restored or ready to download, and SHALL say how many these are. A file chosen by itself SHALL be added all the same. So adding the same folders again after a request SHALL take the files that did not fit before. A file asked for so long ago that its copy has ended SHALL be added again, also when nobody looked at that request since.

#### Scenario: The same folders again
- **WHEN** 1,000 of the 1,200 files of two folders were requested, and the user adds the two folders again
- **THEN** the new basket holds the other 200, and the page says that 1,000 files are already being restored or ready to download

#### Scenario: A file ticked by itself
- **WHEN** the user ticks one of these 1,000 files and adds it
- **THEN** it is in the basket
