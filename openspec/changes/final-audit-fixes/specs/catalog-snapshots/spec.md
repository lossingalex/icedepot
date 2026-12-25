## ADDED Requirements

### Requirement: A snapshot says which deletes it knows
The metadata of a catalog snapshot SHALL hold `icedepot-deletions`, the number of deletion records under `_deletions/` that it takes in. An unchanged catalog SHALL be saved again when that number changed.

#### Scenario: After a delete
- **WHEN** a folder of 250 files is deleted, in 3 groups with a record each, in a bucket with 2 earlier records
- **THEN** the snapshot saved at the end says `5`

## MODIFIED Requirements

### Requirement: Unchanged catalog is not saved again
When the newest snapshot's `icedepot-sha256` equals the SHA-256 of the catalog's part for that bucket, and it takes in the same deletion records, IceDepot SHALL NOT save another snapshot and SHALL say the newest snapshot is up to date.

#### Scenario: Saved twice
- **WHEN** a snapshot is saved and then saved again with no change to the catalog
- **THEN** the bucket holds one snapshot

#### Scenario: Change in another bucket
- **WHEN** a snapshot is saved, an object is then added to another bucket in the catalog, and a snapshot is saved again
- **THEN** the bucket holds one snapshot
