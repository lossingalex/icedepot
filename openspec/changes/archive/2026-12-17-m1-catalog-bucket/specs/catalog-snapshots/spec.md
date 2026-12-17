## MODIFIED Requirements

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

### Requirement: Recovery from object metadata
An object under `data/` that is in no manifest and not in the base for the bucket being read SHALL be recovered from its object metadata when it has an `icedepot-sha256`: recorded as verified in that bucket with the collection and path from its key, the size from the listing, the modified time, batch and capture date from its metadata. An object without `icedepot-sha256` SHALL be listed and not recorded.

#### Scenario: Stopped between upload and manifest
- **WHEN** `data/photos/a.jpg` is in the bucket with IceDepot metadata but in no manifest
- **THEN** the rebuilt catalog records it as verified in that bucket, in collection `photos` at path `a.jpg` with the SHA-256 from its metadata

### Requirement: Missing objects
An object that the base records as verified in the bucket being read and that is not under `data/` SHALL be marked `missing` in the rebuilt catalog and listed. Objects of other buckets SHALL be left as they are.

#### Scenario: Object gone from the bucket
- **WHEN** the snapshot records `data/photos/a.jpg` as verified in the bucket being read and the bucket no longer holds it
- **THEN** the rebuilt catalog marks it missing, and it is not reported safe to delete

#### Scenario: Object of another bucket
- **WHEN** the snapshot records `data/photos/b.jpg` as verified in another bucket
- **THEN** the rebuilt catalog keeps it verified in that bucket

### Requirement: Thumbnails matched by content
For every object of the bucket being read with no thumbnail recorded, the rebuild SHALL record the `s256`, `p1600`, `poster` and `clip480` thumbnails found under `_thumbs/` for its SHA-256.

#### Scenario: Recovered photo with a thumbnail
- **WHEN** a photo is recovered from its object metadata and `_thumbs/<sha>/s256.webp` exists for its content
- **THEN** the rebuilt catalog records that thumbnail for it
