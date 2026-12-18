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

#### Scenario: Manifest thumbnail with another key
- **WHEN** a manifest line records `data/photos/b.jpg` as the `s256` of `a.jpg`
- **THEN** the rebuilt catalog holds `a.jpg` without that thumbnail, and the rebuild lists the line as a problem

### Requirement: Thumbnails matched by content
For every object of the bucket being read with no thumbnail recorded, the rebuild SHALL record the `s256`, `p1600`, `poster` and `clip480` thumbnails found under `_thumbs/` for its SHA-256, only at their standard key `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>`.

#### Scenario: Recovered photo with a thumbnail
- **WHEN** a photo is recovered from its object metadata and `_thumbs/<first two characters of the SHA-256>/<sha>/s256.webp` exists for its content
- **THEN** the rebuilt catalog records that thumbnail for it

#### Scenario: Thumbnail at another key
- **WHEN** an object is under `_thumbs/` for the photo's SHA-256 with a wrong prefix or extension, such as `_thumbs/00/<sha>/s256.mp4`
- **THEN** the rebuilt catalog does not record it
