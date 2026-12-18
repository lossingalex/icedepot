## MODIFIED Requirements

### Requirement: Snapshot objects
A catalog snapshot SHALL be a gzip copy of the catalog's part for the bucket it is saved in (specs/catalog), stored at `_catalog/catalog-<UTC time as YYYYMMDDTHHMMSSZ>-<6 hex characters>.sqlite.gz` in `STANDARD`, with a CRC64NVME checksum, never overwriting an object. Its object metadata SHALL hold `icedepot-sha256` (of the uncompressed catalog), `icedepot-catalog-version`, `icedepot-objects` (the object count), `icedepot-generation` (its catalog generation) and `icedepot-schema`.

#### Scenario: Snapshot saved
- **WHEN** a catalog with 2 objects is saved as a snapshot
- **THEN** the bucket holds one `_catalog/catalog-…sqlite.gz` object in `STANDARD` that unzips to a catalog with those 2 objects, and its metadata holds the catalog's SHA-256, `2` objects and its generation

#### Scenario: Catalog with two buckets
- **WHEN** a catalog holds `a.jpg` in the bucket being saved to and `x.jpg` in another bucket, and a snapshot is saved
- **THEN** the snapshot holds `a.jpg` only, and its metadata says `1` object

### Requirement: Unchanged catalog is not saved again
When the newest snapshot's `icedepot-sha256` equals the SHA-256 of the catalog's part for that bucket, IceDepot SHALL NOT save another snapshot and SHALL say the newest snapshot is up to date.

#### Scenario: Saved twice
- **WHEN** a snapshot is saved and then saved again with no change to the catalog
- **THEN** the bucket holds one snapshot

#### Scenario: Change in another bucket
- **WHEN** a snapshot is saved, an object is then added to another bucket in the catalog, and a snapshot is saved again
- **THEN** the bucket holds one snapshot
