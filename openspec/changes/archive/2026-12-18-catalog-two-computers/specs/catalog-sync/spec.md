## MODIFIED Requirements

### Requirement: Sync record
IceDepot SHALL keep, per bucket, the generation and key of the catalog snapshot the local catalog last matched and the SHA-256 of the local catalog's part for that bucket at that moment (the part a snapshot holds), in `catalog-sync.json` in the app data folder. The file SHALL hold no secret. A missing or unreadable file, or no entry for the bucket, SHALL mean the local catalog was never synced with that bucket.

#### Scenario: Record after a download
- **WHEN** a sync downloads snapshot `S` with generation 4
- **THEN** `catalog-sync.json` holds generation 4, key `S` and the SHA-256 of the local catalog's part for that bucket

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

### Requirement: Bucket newer
When the local catalog is unchanged (or never synced and holding nothing of that bucket) and the bucket's catalog differs from the sync record, the sync SHALL download the bucket's snapshot, check it as the rebuild does, replace the local catalog's records of that bucket with the snapshot's records of that bucket, update the sync record and name the computer that saved it. It SHALL NOT need the archive lock, even while another computer holds it.

#### Scenario: Second computer
- **WHEN** computer A archives a folder, and computer B, with an empty catalog, syncs with the same bucket
- **THEN** B's catalog holds every object A archived, and B's safe-to-delete report on a copy of that folder finds them archived

#### Scenario: Lock held elsewhere
- **WHEN** another computer holds the archive lock and the bucket's catalog is newer
- **THEN** the sync still downloads it and writes nothing to the bucket

### Requirement: Both changed
When the local catalog changed and the bucket's catalog differs from the sync record, the sync SHALL NOT pick one side silently. Under the archive lock it SHALL rebuild from the local catalog's part for that bucket as the base (manifests whose batch the base does not hold, recovered objects, missing objects, thumbnails), replace the local records of that bucket with the result, save it as a new snapshot named in `icedepot.json`, and say what was merged.

#### Scenario: Two computers archived separately
- **WHEN** computers A and B were in sync, A archived folder `x` and saved a snapshot, and B archived folder `y` without saving one
- **THEN** B's sync holds the objects of both `x` and `y`, and the bucket's newest snapshot holds both

## ADDED Requirements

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
