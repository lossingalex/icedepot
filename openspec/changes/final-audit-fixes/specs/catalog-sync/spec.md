## ADDED Requirements

### Requirement: Age of the sync record
The sync record SHALL also hold when the local catalog last matched the bucket, and each sync that finds the two level SHALL renew it.

#### Scenario: Level again
- **WHEN** a sync a day later finds nothing new
- **THEN** the record holds the time of that later sync, taken when it began to look

### Requirement: Sync before saying what is safe
Before the page of an archived folder or its note says what is safe to delete, IceDepot SHALL sync the catalog and wait for that at most 5 seconds. Only a sync that began after the page was asked for SHALL count. The page SHALL NOT sync again when it only refreshes itself.

#### Scenario: Deleted on another computer
- **WHEN** a folder was archived here, another computer deleted it from the archive, and the user opens the folder's page
- **THEN** nothing in the folder is called safe to delete, and the note lists none of its files

### Requirement: No sync before saying what is safe
When that sync was not possible (an upload or other work under way, no connection, no sign-in, another bucket, no answer in time), the page and the note SHALL still open. They SHALL say when this computer's catalog last matched the bucket, and that a file deleted on another computer since then may still be listed as safe.

#### Scenario: While another folder uploads
- **WHEN** the user opens the page of an archived folder during the upload of another one
- **THEN** the page opens and names the time the catalog last matched the bucket beside what is safe

#### Scenario: AWS is slow
- **WHEN** the sync has no answer after 5 seconds
- **THEN** the page opens with that time, and the sync goes on

#### Scenario: Note without a connection
- **WHEN** the user asks for the note while AWS cannot be reached
- **THEN** the note says when this computer's catalog last matched the bucket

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
