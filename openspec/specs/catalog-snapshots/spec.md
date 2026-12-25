# catalog-snapshots Specification

## Purpose

Defines catalog snapshots in the bucket (where and when they are saved and which are kept) and how `icedepot rebuild-catalog` builds the catalog again from snapshots, manifests and object metadata, while only reading the bucket.

## Requirements

### Requirement: Snapshot objects
A catalog snapshot SHALL be a gzip copy of the catalog's part for the bucket it is saved in (specs/catalog), stored at `_catalog/catalog-<UTC time as YYYYMMDDTHHMMSSZ>-<6 hex characters>.sqlite.gz` in `STANDARD`, with a CRC64NVME checksum, never overwriting an object. Its object metadata SHALL hold `icedepot-sha256` (of the uncompressed catalog), `icedepot-catalog-version`, `icedepot-objects` (the object count), `icedepot-generation` (its catalog generation) and `icedepot-schema`.

#### Scenario: Snapshot saved
- **WHEN** a catalog with 2 objects is saved as a snapshot
- **THEN** the bucket holds one `_catalog/catalog-…sqlite.gz` object in `STANDARD` that unzips to a catalog with those 2 objects, and its metadata holds the catalog's SHA-256, `2` objects and its generation

#### Scenario: Catalog with two buckets
- **WHEN** a catalog holds `a.jpg` in the bucket being saved to and `x.jpg` in another bucket, and a snapshot is saved
- **THEN** the snapshot holds `a.jpg` only, and its metadata says `1` object

### Requirement: Unchanged catalog is not saved again
When the newest snapshot's `icedepot-sha256` equals the SHA-256 of the catalog's part for that bucket, and it takes in the same deletion records, IceDepot SHALL NOT save another snapshot and SHALL say the newest snapshot is up to date.

#### Scenario: Saved twice
- **WHEN** a snapshot is saved and then saved again with no change to the catalog
- **THEN** the bucket holds one snapshot

#### Scenario: Change in another bucket
- **WHEN** a snapshot is saved, an object is then added to another bucket in the catalog, and a snapshot is saved again
- **THEN** the bucket holds one snapshot

### Requirement: Rebuild base
`rebuild-catalog` SHALL start from the newest snapshot that can be read and passes the catalog checks (IceDepot's application ID, a known schema version, SQLite integrity check), trying older snapshots in turn and listing each one it could not use. It SHALL start from the snapshot the user names instead, and stop if that one cannot be used. It SHALL start from an empty catalog when asked to use manifests only, or when no snapshot can be used.

#### Scenario: Newest snapshot damaged
- **WHEN** the newest snapshot is not a valid gzip file and an older one is fine
- **THEN** the rebuild starts from the older one and lists the newest as not usable

### Requirement: Rebuild from manifests
The rebuild SHALL read every manifest under `_manifests/` whose batch is not in the base, in name order. Each SHALL add its batch, its objects as verified in the bucket being read with their media and thumbnails, and its aliases. A key already in the catalog for that bucket SHALL NOT be recorded twice. Objects of other buckets held by the base SHALL keep their own bucket. A manifest that cannot be read, or a line with a missing or wrong field, SHALL be listed and skipped.

#### Scenario: Lost catalog
- **WHEN** a folder was archived, the local catalog is gone, and the bucket has no snapshot
- **THEN** the rebuilt catalog holds every archived object as verified in that bucket with its key, size, SHA-256 and modified time, every alias, and the batch, and the safe-to-delete report on that folder gives the same result as before

#### Scenario: Run that stopped before its snapshot
- **WHEN** the newest snapshot was saved before batch `B`, and batch `B` has a manifest
- **THEN** the rebuilt catalog holds the snapshot's records and batch `B`'s objects and aliases

#### Scenario: Snapshot holds another bucket's objects
- **WHEN** the snapshot holds `data/photos/a.jpg` in another bucket, and the bucket being read holds `data/photos/a.jpg` too
- **THEN** the rebuilt catalog holds both, each in its own bucket

#### Scenario: Manifest thumbnail with another key
- **WHEN** a manifest line records `data/photos/b.jpg` as the `s256` of `a.jpg`
- **THEN** the rebuilt catalog holds `a.jpg` without that thumbnail, and the rebuild lists the line as a problem

### Requirement: Recovery from object metadata
An object under `data/` that is in no manifest and not in the base for the bucket being read SHALL be recovered from its object metadata when it has an `icedepot-sha256`: recorded as verified in that bucket with the collection and path from its key, the size from the listing, the modified time, batch and capture date from its metadata. An object without `icedepot-sha256` SHALL be listed and not recorded.

#### Scenario: Stopped between upload and manifest
- **WHEN** `data/photos/a.jpg` is in the bucket with IceDepot metadata but in no manifest
- **THEN** the rebuilt catalog records it as verified in that bucket, in collection `photos` at path `a.jpg` with the SHA-256 from its metadata

### Requirement: Missing objects
An object that the base records in the bucket being read, that is not under `data/` and whose key a deletion record under `_deletions/` names SHALL be removed from the rebuilt catalog and listed as deleted. Otherwise an object that the base records as verified in the bucket being read and that is not under `data/` SHALL be marked `missing` in the rebuilt catalog and listed. Objects of other buckets SHALL be left as they are. A deletion record that cannot be read SHALL be reported as a problem.

#### Scenario: Object gone from the bucket
- **WHEN** the snapshot records `data/photos/a.jpg` as verified in the bucket being read and the bucket no longer holds it
- **THEN** the rebuilt catalog marks it missing, and it is not reported safe to delete

#### Scenario: Object of another bucket
- **WHEN** the snapshot records `data/photos/b.jpg` as verified in another bucket
- **THEN** the rebuilt catalog keeps it verified in that bucket

#### Scenario: Object deleted from the archive
- **WHEN** the snapshot or a manifest records `data/photos/a.jpg`, the bucket no longer holds it, and a deletion record names it
- **THEN** the rebuilt catalog leaves it out and it is not listed as missing

### Requirement: Thumbnails matched by content
For every object of the bucket being read, the rebuild SHALL record each `s256`, `poster`, `p512`, `p1024`, `p1600`, `clip480-5s` and `clip480` found under `_thumbs/` for its SHA-256 that is not recorded for it yet, also when others are, and only at their standard key `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>`.

#### Scenario: Recovered photo with a thumbnail
- **WHEN** a photo is recovered from its object metadata and `_thumbs/<first two characters of the SHA-256>/<sha>/s256.webp` exists for its content
- **THEN** the rebuilt catalog records that thumbnail for it

#### Scenario: Recovered video with a 5-second clip
- **WHEN** a video is recovered and `_thumbs/<first two characters of the SHA-256>/<sha>/clip480-5s.mp4` exists for its content
- **THEN** the rebuilt catalog records that clip for it

#### Scenario: Preview left out by an older version
- **WHEN** the base snapshot records a photo's `s256` only, and `_thumbs/<first two characters of the SHA-256>/<sha>/p512.webp` exists for its content
- **THEN** the rebuilt catalog records both

#### Scenario: Thumbnail at another key
- **WHEN** an object is under `_thumbs/` for the photo's SHA-256 with a wrong prefix or extension, such as `_thumbs/00/<sha>/s256.mp4`
- **THEN** the rebuilt catalog does not record it

### Requirement: Rebuild only reads the bucket
The rebuild SHALL only list and read objects in the bucket. It SHALL NOT write, change or delete any object.

#### Scenario: Bucket unchanged
- **WHEN** a catalog is rebuilt
- **THEN** the bucket holds the same objects and versions as before

### Requirement: Recovered PDFs keep their media record
A PDF recovered from its object metadata SHALL get a media record of kind `other` with its file date, as the archive gave it, so its largest preview is chosen as for an archived PDF.

#### Scenario: Recovered PDF
- **WHEN** `data/papers/letter.pdf` is recovered from its metadata and its `p512` is under `_thumbs/`
- **THEN** its media record has kind `other`, and its largest preview is `p512`

### Requirement: The newest 10 snapshots are kept
After saving a snapshot, IceDepot SHALL remove the snapshots older than the newest 10. It SHALL only remove keys under `_catalog/` that match the snapshot name, and SHALL never write or delete under `data/`. A removal that fails SHALL be reported and SHALL NOT undo the save.

#### Scenario: Eleventh snapshot
- **WHEN** the bucket holds 10 snapshots and another file under `_catalog/`, and a new snapshot is saved
- **THEN** the oldest snapshot is removed, 10 snapshots remain, and the other file is still there

#### Scenario: Older IceDepot kept more
- **WHEN** the bucket holds 30 snapshots and a new one is saved
- **THEN** the newest 10 remain

### Requirement: Snapshot columns are checked
A downloaded catalog snapshot whose tables do not have exactly the columns of the catalog schema SHALL be refused as unusable. Names read from a snapshot SHALL NOT become part of an SQL statement.

#### Scenario: Extra column
- **WHEN** a snapshot's objects table has a column IceDepot does not know
- **THEN** the snapshot is refused and the local catalog is unchanged

### Requirement: The manifest of a run cut off
When the base holds a batch only from object metadata, and its manifest is in the bucket now, the rebuild SHALL read that manifest too. Its object lines SHALL replace what was recovered for objects with the same content, with the name, the media and the thumbnails of the line. The other paths of such an object, and the place it was moved to, SHALL stay. The alias lines SHALL be added as those of any other manifest.

#### Scenario: Manifest written later
- **WHEN** computer B's run is cut off before its manifest, computer A merges and recovers `data/phone/n.txt`, and B then writes the manifest, which also says that `phone/copy.txt` is `data/family/x.txt`
- **THEN** A's next merge records `phone/copy.txt`, and deleting `family` on A keeps `data/family/x.txt`

### Requirement: Other paths of a recovered object
Objects that are in no manifest SHALL be recovered before the alias lines are added, so that a path another run recorded for such an object is kept. When S3 does not give the details of an object that an alias line names, the rebuild or merge SHALL stop and change nothing.

#### Scenario: Third computer
- **WHEN** `data/phone/n.txt` is in no manifest, and a manifest of another run names `work/n.txt` as another path of it
- **THEN** a rebuild records `data/phone/n.txt` with its other path `work/n.txt`

### Requirement: Paths recorded for other content
An alias line that holds a SHA-256 SHALL be left out when the object at its key has another one: the file it named was deleted, and the key was used again. The audit SHALL leave it out too.

#### Scenario: Key used again
- **WHEN** computer B, not synced since, records `phone/copy.txt` as another path of `data/family/x.txt` after computer A deleted that object, and A then archives another file at that key
- **THEN** no catalog lists `phone/copy.txt` as a path of the new file

### Requirement: A snapshot says which deletes it knows
The metadata of a catalog snapshot SHALL hold `icedepot-deletions`, the number of deletion records under `_deletions/` that it takes in. An unchanged catalog SHALL be saved again when that number changed.

#### Scenario: After a delete
- **WHEN** a folder of 250 files is deleted, in 3 groups with a record each, in a bucket with 2 earlier records
- **THEN** the snapshot saved at the end says `5`
