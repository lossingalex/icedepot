# integrity-audit Specification

## Purpose

Defines the read-only integrity audit: how `icedepot audit` and the `/audit` page compare the objects under `data/`, the local catalog and the manifests under `_manifests/` (and, on request, each object's stored metadata), and report missing, extra or mismatched items as problems or notes without changing the bucket, the catalog or any local file.

## Requirements

### Requirement: Read-only audit
IceDepot SHALL audit the signed-in bucket by listing the objects under `data/`, `_manifests/` and `_thumbs/`, reading every manifest under `_manifests/` and reading the local catalog's records of that bucket. The audit SHALL NOT write, copy or delete anything in the bucket, SHALL NOT change the local catalog and SHALL NOT read any local file other than the catalog. Records of other buckets in the local catalog SHALL be ignored.

#### Scenario: Nothing changes
- **WHEN** the audit runs on an archived folder
- **THEN** the bucket's object versions and the local catalog are the same before and after

#### Scenario: Clean archive
- **WHEN** a folder was archived by IceDepot and nothing changed since
- **THEN** the audit reports no problem and no note, with the counts of objects in the bucket, the catalog and the manifests

### Requirement: Missing and extra objects
The audit SHALL report as problems: an object the catalog records as verified that the bucket does not hold; an object under `data/` that the catalog does not record; an object in the bucket and the catalog that no manifest lists, when its batch is finished; and an object a manifest lists and the bucket holds that the catalog does not record.

#### Scenario: Object gone from the bucket
- **WHEN** an object recorded as verified is no longer in the bucket
- **THEN** the audit reports it as in the catalog but not in the bucket

#### Scenario: Catalog behind the bucket
- **WHEN** the bucket holds objects that the local catalog does not record
- **THEN** each is reported as not in the catalog, and the command suggests `icedepot sync` or `icedepot rebuild-catalog`

#### Scenario: Object without a manifest
- **WHEN** an object of a finished batch is in the bucket and the catalog but in no manifest
- **THEN** the audit reports it as in no manifest

### Requirement: Mismatches
The audit SHALL report a mismatch when the size differs between the bucket listing, the catalog and the manifest; when the SHA-256, the CRC64NVME checksum, the collection, the path or the modified time differ between the catalog and the manifest; or when the storage class in the bucket listing differs from the one the catalog records. A value missing on one side SHALL not count as a mismatch.

#### Scenario: Size differs
- **WHEN** the catalog records a size that differs from the object's size in the bucket
- **THEN** the audit reports a mismatch naming the key and both sizes

#### Scenario: Hash differs between catalog and manifest
- **WHEN** the catalog and the manifest record different SHA-256 values for a key
- **THEN** the audit reports a mismatch naming the key

### Requirement: Manifest problems
The audit SHALL report a manifest that cannot be read or is not a valid gzip JSON Lines file, a manifest line with a missing or wrong field, and a key listed as an object in more than one manifest. The rest of the audit SHALL go on.

#### Scenario: Damaged manifest
- **WHEN** a file under `_manifests/` is not valid gzip
- **THEN** the audit reports that manifest and still compares the bucket with the catalog

### Requirement: Aliases
The audit SHALL compare the aliases (other paths of a duplicate) the manifests list with those the catalog records for the bucket, and report as problems an alias in a manifest whose object the catalog records but whose path it does not, and an alias in the catalog, of a finished batch, that no manifest lists.

#### Scenario: Alias lost from the catalog
- **WHEN** a manifest lists an alias that the catalog does not hold
- **THEN** the audit reports the alias with its collection and path

### Requirement: Thumbnails
The audit SHALL report as a problem a thumbnail or preview the catalog records for an object of the bucket that is not under `_thumbs/`, and as a note a file under `_thumbs/` whose content no catalog record of the bucket and no manifest line has.

#### Scenario: Thumbnail gone
- **WHEN** a thumbnail the catalog records is not in the bucket
- **THEN** the audit reports it as a missing thumbnail

### Requirement: Notes
The audit SHALL report as notes, not problems: objects still uploading or of a batch whose run did not finish, objects a catalog rebuild recorded from their own metadata because no manifest lists them, objects the catalog already marks missing that the bucket still does not hold, objects a manifest lists that are neither in the bucket nor in the catalog (as after a delete from the archive), and unused thumbnails. Notes SHALL NOT change the exit code.

#### Scenario: Unfinished run
- **WHEN** an archive run stopped after uploading an object and before writing its manifest
- **THEN** the object is a note that the next archive run finishes it, not a problem

#### Scenario: Recovered after a stopped run
- **WHEN** a rebuild recorded objects from their metadata because their manifest was never written
- **THEN** they are notes, not problems

#### Scenario: Deleted from the archive
- **WHEN** a manifest lists a key that is neither in the bucket nor in the catalog
- **THEN** the audit reports it as a note

### Requirement: Optional object check
With the object check turned on, the audit SHALL send one HeadObject for each object under `data/` and compare the stored `icedepot-sha256`, CRC64NVME checksum and size with the catalog and the manifest, and report an object without `icedepot-sha256` and an object that cannot be checked. It SHALL read object metadata only, never object content, and SHALL NOT start a restore. Without it, the audit SHALL send no HeadObject.

#### Scenario: Metadata differs
- **WHEN** an object's `icedepot-sha256` differs from the catalog's SHA-256 and the object check is on
- **THEN** the audit reports a mismatch naming the key

#### Scenario: Check off
- **WHEN** the audit runs without the object check
- **THEN** no HeadObject is sent

### Requirement: Audit command
`icedepot audit` SHALL check the sign-in, say that nothing is changed, run the audit, print the counts, the problems and the notes grouped by kind, and exit with 1 when there is a problem or the audit could not run, 0 otherwise. `--check-objects` SHALL turn on the object check. `--json` SHALL print the report as one JSON object instead of text.

#### Scenario: Problems found
- **WHEN** the audit finds a problem
- **THEN** the command prints it under its kind and exits with 1

#### Scenario: JSON report
- **WHEN** the user runs `icedepot audit --json`
- **THEN** the output is one JSON object with the bucket, the counts, the problems and the notes

### Requirement: Audit page
The local web interface SHALL have the audit on the health page (`/health#audit`; `/audit` leads there), with a button and a box for the object check. The button SHALL need the page's CSRF token and SHALL run the audit in the background as the server's one run, never at the same time as an archive run or a catalog sync.

#### Scenario: Run from the page
- **WHEN** a signed-in user presses the audit button on `/health`
- **THEN** the audit runs once and the page shows its result

#### Scenario: Busy server
- **WHEN** an archive run is under way and the user presses the audit button
- **THEN** the audit does not start and the page says another run is under way

### Requirement: Audit page result
The health page SHALL show that the audit is running, then the last result of this server run: the counts, the problems and the notes grouped by kind, or why the audit could not run. When the user is not signed in, the page SHALL say so and offer no audit button.

#### Scenario: Signed out
- **WHEN** the user is not signed in and opens `/health`
- **THEN** the page says so and shows no audit button

### Requirement: Audit page errors are fixed texts
When the audit cannot run, the health page SHALL show a fixed text that says whether the bucket or the catalog could not be read. The error's own text SHALL only go to the server's log.

#### Scenario: S3 refuses
- **WHEN** S3 refuses the listing with a message that names the role
- **THEN** the page says the bucket could not be read, without the role's name, and the log has the message

### Requirement: Deleted from the archive is no problem
The audit SHALL read the deletion records under `_deletions/`. It SHALL leave out what a manifest says of a file that was deleted before its key was used again, and of a path that was taken out of the records after the manifest was written, by the times S3 received them. A deletion record that cannot be read SHALL be a problem.

#### Scenario: Folder deleted and archived again
- **WHEN** a folder was deleted and archived again, with one of its files edited since
- **THEN** the audit reports no problem

#### Scenario: Place taken out
- **WHEN** a folder was deleted and one of its files stayed in the archive at another place
- **THEN** the audit reports no problem
