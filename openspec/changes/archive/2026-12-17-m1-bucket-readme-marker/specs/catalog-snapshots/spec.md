## MODIFIED Requirements

### Requirement: Snapshot objects
A catalog snapshot SHALL be a gzip copy of the whole catalog file, stored at `_catalog/catalog-<UTC time as YYYYMMDDTHHMMSSZ>-<6 hex characters>.sqlite.gz` in `STANDARD`, with a CRC64NVME checksum, never overwriting an object. Its object metadata SHALL hold `icedepot-sha256` (of the uncompressed catalog), `icedepot-catalog-version`, `icedepot-objects` (the object count), `icedepot-generation` (its catalog generation) and `icedepot-schema`.

#### Scenario: Snapshot saved
- **WHEN** a catalog with 2 objects is saved as a snapshot
- **THEN** the bucket holds one `_catalog/catalog-…sqlite.gz` object in `STANDARD` that unzips to a catalog with those 2 objects, and its metadata holds the catalog's SHA-256, `2` objects and its generation
