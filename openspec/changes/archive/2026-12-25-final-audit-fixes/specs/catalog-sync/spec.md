## ADDED Requirements

### Requirement: Age of the sync record
The sync record SHALL also hold when the local catalog last matched the bucket, and each sync that finds the two level SHALL renew it.

#### Scenario: Level again
- **WHEN** a sync a day later finds nothing new
- **THEN** the record holds the time of that later sync, taken when it began to look

### Requirement: Look before saying what is safe
Before the page of an archived folder or its note says what is safe to delete, IceDepot SHALL look whether the bucket has a catalog or a deletion record that this computer does not know, whatever else it does at that moment. When it has, IceDepot SHALL sync, and only a sync that began after the page was asked for SHALL count. Both together SHALL take at most 5 seconds. The page SHALL NOT look again when it only refreshes itself.

#### Scenario: Deleted on another computer
- **WHEN** a folder was archived here, another computer deleted it from the archive, and the user opens the folder's page
- **THEN** nothing in the folder is called safe to delete, and the note lists none of its files

#### Scenario: While another folder uploads
- **WHEN** nothing changed elsewhere, and the user opens the page of an archived folder during the upload of another one
- **THEN** the page says what is safe and when that was checked

#### Scenario: A large archive
- **WHEN** the archive holds 60,000 photos and nothing changed elsewhere
- **THEN** the page opens without a full comparison of the catalogs

### Requirement: No answer before saying what is safe
When IceDepot could not look or could not sync (an upload or other work under way, no connection, no sign-in, another bucket, the lock of another computer, no answer in time), the page and the note SHALL still open. They SHALL say when this computer's catalog last matched the bucket, and that a file deleted on another computer since then may still be listed as safe.

#### Scenario: New, and an upload under way
- **WHEN** another computer deleted files, and the user opens the page during an upload here
- **THEN** the page opens and names the time the catalog last matched the bucket beside what is safe

#### Scenario: AWS is slow
- **WHEN** there is no answer after 5 seconds
- **THEN** the page opens with that time, and a sync under way goes on

#### Scenario: Note without a connection
- **WHEN** the user asks for the note while AWS cannot be reached
- **THEN** the note says when this computer's catalog last matched the bucket

### Requirement: Deletes that no catalog takes in yet
A deletion record that the bucket's catalog does not take in SHALL count as a change in the bucket: the delete is under way on another computer, or was cut off before its catalog was saved. A sync, and each run before it saves a catalog, SHALL then merge, under the lock. A run that deletes SHALL do it before its own records. When the records cannot be listed, IceDepot SHALL NOT say that the catalog is level.

#### Scenario: Cut off
- **WHEN** another computer deleted a folder and lost its power before it saved the catalog, and its lock has run out
- **THEN** the next sync here takes the delete in, and calls none of those files safe

#### Scenario: Under way
- **WHEN** another computer is deleting a folder, and the user opens the page of that folder here
- **THEN** the page says that it was not checked

#### Scenario: Then an upload here
- **WHEN** a delete was cut off on another computer, and this computer uploads a folder
- **THEN** the catalog saved after the upload holds none of the deleted files

#### Scenario: Catalog of an older IceDepot
- **WHEN** the catalog does not say how many records it takes in
- **THEN** a record that S3 received after that catalog, or in the same second, counts as not taken in

#### Scenario: New computer
- **WHEN** a delete was cut off on one computer, and another computer with no catalog, or an older one, syncs
- **THEN** it downloads the bucket's catalog first and then takes the delete in, so the folder and the result of each upload stay known

#### Scenario: Catalog removed by hand
- **WHEN** the catalog file that the bucket names was deleted on the AWS page, and there is a deletion record
- **THEN** the next sync of a computer whose catalog is up to date or has changes of its own saves a new one, and uploads and deletes go on; a computer that is behind is told to run `icedepot rebuild-catalog` first

## MODIFIED Requirements

### Requirement: Home page sync
When the overview or the health page finds the sign-in ready, IceDepot SHALL start a sync in the background when this server run made none yet, or when the last one is more than 10 minutes old, and both pages SHALL show one line on the catalog: syncing, up to date, downloaded (from which computer, and when it was saved, in local time and in words), uploaded, merged, left for later (and why), or the error. The health page SHALL offer a "Sync now" button that starts another sync.

#### Scenario: Page after start
- **WHEN** the user opens the overview while signed in, and the sync has downloaded the other computer's catalog
- **THEN** the page says the catalog saved by that computer was downloaded

#### Scenario: The next day
- **WHEN** a catalog saved today at 21:35 was downloaded, and the user opens the overview again the next day without a new sync
- **THEN** the page says it was saved yesterday, 21:35

#### Scenario: A server that runs for days
- **WHEN** another computer deleted files, and the user opens the overview hours after the last sync
- **THEN** a new sync starts, and the overview follows it
