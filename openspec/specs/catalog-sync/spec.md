# catalog-sync Specification

## Purpose

Defines how `icedepot sync`, the archive command and the home page keep the catalog of each computer level with the catalog saved in the bucket: downloading it when only the bucket changed, uploading under the archive lock when only this computer changed, and merging when both did, without touching local files or archived originals.

## Requirements

### Requirement: Sync record
IceDepot SHALL keep, per bucket, the generation and key of the catalog snapshot the local catalog last matched and the SHA-256 of the local catalog's part for that bucket at that moment (the part a snapshot holds), in `catalog-sync.json` in the app data folder. The file SHALL hold no secret. A missing or unreadable file, or no entry for the bucket, SHALL mean the local catalog was never synced with that bucket.

#### Scenario: Record after a download
- **WHEN** a sync downloads snapshot `S` with generation 4
- **THEN** `catalog-sync.json` holds generation 4, key `S` and the SHA-256 of the local catalog's part for that bucket

### Requirement: Bucket catalog state
The bucket's catalog SHALL be the snapshot that `icedepot.json` names. When `icedepot.json` names none, it SHALL be the newest snapshot under `_catalog/`, with the generation from its metadata. A bucket with neither SHALL have no catalog. An `icedepot.json` made by a newer IceDepot, or that cannot be read, SHALL stop the sync with nothing changed.

#### Scenario: Marker without a catalog
- **WHEN** `icedepot.json` has no catalog block and the bucket holds snapshots
- **THEN** the sync compares the local catalog with the newest snapshot

### Requirement: Local changes are detected
The local catalog SHALL count as changed for a bucket when the SHA-256 of its part for that bucket differs from the one in the sync record. With no sync record, it SHALL count as changed when it holds any object or batch of that bucket. A local catalog with nothing of that bucket SHALL never count as changed, so it is never sent over the bucket's catalog. Records of other buckets SHALL NOT count.

#### Scenario: Run that ended before its snapshot
- **WHEN** a computer synced, then recorded a new object, and no snapshot was saved
- **THEN** the next sync sees the local catalog as changed

#### Scenario: Local catalog lost
- **WHEN** a computer that synced before has lost its local catalog
- **THEN** the sync downloads the bucket's catalog and uploads nothing

#### Scenario: Change in another bucket
- **WHEN** a computer synced with bucket `A`, then recorded an object in bucket `X` only
- **THEN** the next sync with bucket `A` reports up to date

### Requirement: Up to date
When the local catalog is unchanged and the bucket's catalog is the one in the sync record, the sync SHALL change nothing and say the catalog is up to date.

#### Scenario: Nothing changed
- **WHEN** a sync runs twice with no change between
- **THEN** the second sync reads the bucket only and reports up to date

### Requirement: Bucket newer
When the local catalog is unchanged (or never synced and holding nothing of that bucket) and the bucket's catalog differs from the sync record, the sync SHALL download the bucket's snapshot, check it as the rebuild does, replace the local catalog's records of that bucket with the snapshot's records of that bucket, update the sync record and name the computer that saved it. It SHALL NOT need the archive lock, even while another computer holds it.

#### Scenario: Second computer
- **WHEN** computer A archives a folder, and computer B, with an empty catalog, syncs with the same bucket
- **THEN** B's catalog holds every object A archived, and B's safe-to-delete report on a copy of that folder finds them archived

#### Scenario: Lock held elsewhere
- **WHEN** another computer holds the archive lock and the bucket's catalog is newer
- **THEN** the sync still downloads it and writes nothing to the bucket

### Requirement: Unusable snapshot
When the bucket's snapshot cannot be downloaded or fails the catalog checks, the sync SHALL stop with the local catalog unchanged and suggest `icedepot rebuild-catalog`.

#### Scenario: Damaged snapshot
- **WHEN** the snapshot `icedepot.json` names is not a valid gzip file
- **THEN** the sync stops, the local catalog is unchanged, and the message names `icedepot rebuild-catalog`

### Requirement: Local newer
When the local catalog changed and the bucket's catalog is the one in the sync record (or the bucket has no catalog), the sync SHALL take the archive lock, save a snapshot of the local catalog, write its generation to `icedepot.json`, release the lock and update the sync record. When the lock is held by another computer, it SHALL change nothing and say which computer holds the lock.

#### Scenario: Upload after a stopped run
- **WHEN** the local catalog changed after the last sync and the bucket's catalog did not
- **THEN** a new snapshot with the next generation is saved and `icedepot.json` names it

#### Scenario: Lock held elsewhere
- **WHEN** the local catalog changed and another computer holds the lock
- **THEN** nothing is written to the bucket or the local catalog, and the sync names that computer

### Requirement: Both changed
When the local catalog changed and the bucket's catalog differs from the sync record, the sync SHALL NOT pick one side silently. Under the archive lock it SHALL rebuild from the local catalog's part for that bucket as the base (manifests whose batch the base does not hold, recovered objects, missing objects, thumbnails), replace the local records of that bucket with the result, save it as a new snapshot named in `icedepot.json`, and say what was merged.

#### Scenario: Two computers archived separately
- **WHEN** computers A and B were in sync, A archived folder `x` and saved a snapshot, and B archived folder `y` without saving one
- **THEN** B's sync holds the objects of both `x` and `y`, and the bucket's newest snapshot holds both

### Requirement: Merge keeps the old catalog
Before a merge replaces the local catalog, IceDepot SHALL keep a copy of the old one in the app data folder and name it. When another computer holds the lock, a merge SHALL change nothing and say which computer holds it.

#### Scenario: Copy kept
- **WHEN** a sync merges
- **THEN** a `catalog-before-sync-…sqlite` copy of the old local catalog is in the app data folder

#### Scenario: Lock held elsewhere
- **WHEN** both sides changed and another computer holds the lock
- **THEN** nothing is written to the bucket or the local catalog

### Requirement: Own snapshots are recorded
After this computer saves a snapshot (archive, `icedepot snapshot` or sync) and `icedepot.json` names it, IceDepot SHALL update the sync record with its generation, key and the SHA-256 of the catalog it holds, so the next sync reports up to date.

#### Scenario: Sync after an archive
- **WHEN** a computer archives a folder and then syncs
- **THEN** the sync reports up to date

### Requirement: Sync only touches the catalog
A sync SHALL NOT write, change or delete anything under `data/`. Under `_manifests/` it SHALL only add the manifests of runs cut off, and it SHALL NOT touch any local file other than the catalog, its kept copy and `catalog-sync.json`.

#### Scenario: Merge leaves data alone
- **WHEN** a sync merges two catalogs
- **THEN** the objects under `data/` and `_manifests/` are the same as before

### Requirement: Sync command
`icedepot sync` SHALL check the sign-in, run the sync for the sign-in's bucket and print what it did. It SHALL exit with 0 when the catalog is up to date, downloaded, uploaded or merged, and with 1 when it was signed out, stopped by an error, or left changes because another computer holds the lock.

#### Scenario: Sync from the terminal
- **WHEN** the user runs `icedepot sync` on a second computer
- **THEN** it prints that the catalog saved by the first computer was downloaded and exits with 0

### Requirement: Archive syncs first
`icedepot archive` (not the dry run) SHALL sync after the sign-in and lock checks and before planning. A sync that fails or is left for later SHALL be printed as a warning, and the archive SHALL go on.

#### Scenario: Files archived on the other computer
- **WHEN** computer A archived a folder and computer B archives a copy of it
- **THEN** B's archive syncs first and reports every file as already archived, uploading nothing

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

### Requirement: Other buckets are kept
A sync, a merge or a snapshot for one bucket SHALL NOT change, drop or send the local records of another bucket. A snapshot that holds records of several buckets (saved by an older IceDepot) SHALL give only its records of the bucket being synced.

#### Scenario: Two buckets on one computer
- **WHEN** a computer holds records in buckets `A` and `X`, and a sync with `A` downloads another computer's catalog
- **THEN** the local catalog still holds every record of `X`, and no snapshot in `A` holds a record of `X`

### Requirement: Snapshots under the lock merge first
Before IceDepot saves a snapshot under the archive lock (after an archive from the terminal or the page, when an archive had nothing to upload, and for `icedepot snapshot`), it SHALL compare the bucket's catalog (as for a sync, read when the lock was taken) with this computer's sync record for that bucket. When they differ, it SHALL first merge as a sync does when both sides changed, keeping a copy of the old local catalog, then save the merged catalog, and say that it merged.

#### Scenario: Two computers archive in turn
- **WHEN** computers one and two both synced a bucket holding `seed.jpg`, then one archives `b1.jpg`, then two archives `b2.jpg`, and then both sync
- **THEN** both local catalogs and the bucket's newest snapshot hold `seed.jpg`, `b1.jpg` and `b2.jpg`

#### Scenario: Nothing newer in the bucket
- **WHEN** a computer archives while the bucket's catalog is the one in its sync record
- **THEN** it saves its catalog as the next snapshot without merging

### Requirement: Lost lock saves no snapshot
When the archive lock was taken over by another run while this run worked, IceDepot SHALL NOT save a snapshot or write `icedepot.json`, and SHALL say that no snapshot was saved and that the next sync brings the catalogs together.

#### Scenario: Lock taken over during an upload
- **WHEN** another computer takes over the archive lock while this computer uploads
- **THEN** no snapshot is saved after the upload and the run warns that no snapshot was saved

### Requirement: Home page follows a running sync
While a sync runs, the overview and the health page SHALL load again by themselves when it has ended: with JavaScript they ask the local server every few seconds, without it they reload every few seconds. They SHALL stop once the sync has ended.

#### Scenario: Sync ends
- **WHEN** the home page is open while a sync runs, and the sync ends
- **THEN** the page shows the result of the sync without the user reloading it, and no longer reloads itself

### Requirement: A change during a sync is kept
Before a sync replaces the local records of a bucket, it SHALL check in the same transaction that they are still the ones it started from. When they changed meanwhile, such as by a move, it SHALL leave them as they are and say to sync again.

#### Scenario: Moved while downloading
- **WHEN** the user moves a folder while a sync downloads the other computer's catalog
- **THEN** the local catalog keeps the move, and the sync says that the catalog changed meanwhile

### Requirement: Runs cut off are finished before a catalog is saved
Before a snapshot is saved under the lock, and after its merge if there is one, IceDepot SHALL finish the batches that this computer's catalog holds as unfinished, as an archive run does, so that every path in a saved catalog is also in a manifest. The sync SHALL say which it finished. When a manifest cannot be written, or the run is still at work in this process, no snapshot SHALL be saved, and the message SHALL say why. A sync SHALL do this also when the catalog is the same as the bucket's.

#### Scenario: Power cut during an archive run
- **WHEN** the power goes before a run writes its manifest, and IceDepot is opened again on that computer
- **THEN** the sync writes the manifest and saves the catalog, and a merge on another computer knows every path of that run

#### Scenario: Manifest refused
- **WHEN** S3 refuses the manifest of the run
- **THEN** the sync saves no catalog and says so, and the next one tries again

#### Scenario: Catalog saved by an older IceDepot
- **WHEN** an older IceDepot saved a catalog that holds a run cut off, and this computer's catalog is the same
- **THEN** the next sync writes the manifest of that run

### Requirement: A merge is complete or not done
When S3 does not hand over a manifest or a deletion record during a merge, the merge SHALL stop, change nothing and say why. One that S3 hands over and that is not valid SHALL be listed and skipped, as in a rebuild.

#### Scenario: Deletion records not listed
- **WHEN** S3 refuses to list `_deletions/` while a computer merges
- **THEN** the local catalog and the bucket's catalog stay as they are, and the next sync merges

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
