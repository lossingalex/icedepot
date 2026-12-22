# bucket-files Specification

## Purpose

Defines the two files at the root of the bucket: README.txt, which explains how to get the files back without IceDepot, and icedepot.json, which marks the bucket, keeps the catalog generation and holds the write lock that lets only one computer change the archive at a time.

## Requirements

### Requirement: Bucket README content
`README.txt` at the bucket root SHALL be plain ASCII text in `STANDARD`, with `icedepot-readme` (the text version) and `icedepot-schema` in its object metadata. It SHALL name the bucket and its region, say that IceDepot is not needed to get files back, and say what `data/`, `_thumbs/`, `_manifests/`, `_catalog/`, `_restores/`, `_deletions/` and `icedepot.json` hold.

#### Scenario: README written
- **WHEN** the README is written to the bucket `icedepot-123456789012-us-east-1`
- **THEN** `README.txt` is in `STANDARD`, names that bucket and `us-east-1`, and lists each top-level folder

### Requirement: Bucket README recovery steps
The README SHALL explain how to restore one file in the AWS console (Initiate restore, number of days, Bulk retrieval tier, wait up to 48 hours, then Download), how to restore and download with the AWS command line, that restores and downloads cost money, how to check a file against its SHA-256 (`icedepot-sha256` metadata and the manifests), and not to delete, rename or change the storage class of objects under `data/`.

#### Scenario: Family member reads the README
- **WHEN** someone opens `README.txt` in the AWS console
- **THEN** it explains Initiate restore, the Bulk tier, the 48-hour wait, Download, the AWS CLI commands, the costs and the SHA-256 check

### Requirement: When the README is written
Before an archive run writes to the bucket, IceDepot SHALL write `README.txt` when it is missing, and SHALL replace it when its `icedepot-readme` version is older than IceDepot's, only if it is still the version IceDepot read. It SHALL leave a README with the same or a newer version, or without the `icedepot-readme` mark, as it is. A README that cannot be written SHALL be reported and SHALL NOT stop the archive.

#### Scenario: No README yet
- **WHEN** a folder is archived to a bucket with no `README.txt`
- **THEN** the bucket holds IceDepot's `README.txt`

#### Scenario: Older README
- **WHEN** the bucket holds a README written by IceDepot with an older text version
- **THEN** it is replaced by the current text, and the bucket keeps the old one as a previous version

#### Scenario: README replaced by the owner
- **WHEN** the bucket holds a `README.txt` without the `icedepot-readme` mark
- **THEN** it is left unchanged

### Requirement: Bucket marker
`icedepot.json` at the bucket root SHALL be a JSON object in `STANDARD` with `"icedepot": "bucket marker"`, `layout_version` (now `1`), `catalog` (generation, snapshot key, device and UTC time of the newest snapshot, or `null`), `lock` (lock ID, device, start and expiry in UTC, or `null`) and `updated_by` (the IceDepot version). IceDepot SHALL create it when it is missing.

#### Scenario: First archive
- **WHEN** a folder is archived to a bucket with no `icedepot.json`
- **THEN** the bucket holds `icedepot.json` with layout version 1, the generation and key of the snapshot just saved, and no lock

### Requirement: Unreadable marker
An `icedepot.json` that is not valid JSON or lacks the marker fields SHALL be reported as unreadable and SHALL NOT be written to, except by `icedepot unlock` after the user agrees.

#### Scenario: Damaged marker
- **WHEN** `icedepot.json` is not valid JSON and the user runs `icedepot archive`
- **THEN** nothing is uploaded and the output says the file cannot be read and to run `icedepot unlock`

### Requirement: Newer bucket layout
When `icedepot.json` has a layout version above the one IceDepot knows, IceDepot SHALL NOT write anything to the bucket and SHALL ask the user to update IceDepot.

#### Scenario: Bucket from a newer IceDepot
- **WHEN** `icedepot.json` has layout version 2 and the user runs `icedepot archive`
- **THEN** nothing is uploaded and the output asks to update IceDepot

### Requirement: Catalog generation
Each new catalog snapshot SHALL get a generation number one above the highest of the generation in `icedepot.json` and the generation of the newest snapshot. When the run ends, `icedepot.json` SHALL hold that generation, the snapshot key, the device name and the time. An unchanged catalog SHALL NOT get a new generation.

#### Scenario: Two snapshots
- **WHEN** a folder is archived, then another folder is archived
- **THEN** the second snapshot has generation 2, and `icedepot.json` names it with generation 2

#### Scenario: Marker lost
- **WHEN** `icedepot.json` is gone and the newest snapshot has generation 4, and a new snapshot is saved
- **THEN** the new snapshot has generation 5

### Requirement: One writer at a time
A command that writes to the archive SHALL first take the lock in `icedepot.json`, with an S3 conditional write on the version it read (or "only if absent" when there is none). When another run holds a lock that has not expired, the command SHALL stop before it writes anything and say which device holds it and until when. An expired lock SHALL be taken over, and the command SHALL say so.

#### Scenario: Another computer is archiving
- **WHEN** a lock held by `laptop` expires in 10 minutes and the user runs `icedepot archive` on another computer
- **THEN** nothing is uploaded, and the output names `laptop` and the expiry time

#### Scenario: Two computers take the lock at once
- **WHEN** two runs read `icedepot.json` and both try to write their lock on that version
- **THEN** only one write succeeds, and the other run reads the file again and sees the lock as busy

#### Scenario: Run that stopped
- **WHEN** the lock in `icedepot.json` expired 20 minutes ago and the user runs `icedepot archive`
- **THEN** the run takes the lock, says it took over an expired lock, and archives the folder

### Requirement: Lock lifetime and release
The lock SHALL expire 15 minutes after it was taken or last renewed, and SHALL be renewed every 5 minutes while the command runs. It SHALL be released when the command ends, even after an error, by writing `icedepot.json` again, never by deleting it. A release SHALL NOT remove a lock that is no longer the run's own.

#### Scenario: Lock released
- **WHEN** an archive run ends, with or without an error
- **THEN** `icedepot.json` has no lock

#### Scenario: Long run
- **WHEN** an upload goes on for more than 15 minutes
- **THEN** the lock is renewed and another computer still sees it as busy

### Requirement: A lost lock stops the run
An archive run SHALL check whether its lock was taken over by another run before each file, before each chunk and while waiting for free space. When it was, the run SHALL stop after the file under way, keep what is verified with its manifest, and say why it stopped and to archive the folder again later. The command SHALL exit with a non-zero status.

#### Scenario: Lock taken over while waiting for space
- **WHEN** a chunked run waits for free space and another computer takes over its lock
- **THEN** the run stops, uploads nothing more and says another run took over the lock
