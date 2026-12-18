## MODIFIED Requirements

### Requirement: Rebuild command
`icedepot rebuild-catalog` SHALL rebuild the catalog from the bucket, print the base used, the counts and every problem, unrecoverable object and missing object, then replace the local catalog's records of that bucket with the rebuilt records of that bucket, keeping the records of other buckets. `--from-manifests` SHALL skip snapshots and `--snapshot KEY` SHALL name the snapshot to start from. It SHALL exit with 1 when the user says no or anything was listed, else 0.

#### Scenario: Rebuild with no local catalog
- **WHEN** the user runs `icedepot rebuild-catalog` and there is no local catalog
- **THEN** the local catalog is created with the rebuilt records without a question

#### Scenario: Other bucket kept
- **WHEN** the local catalog holds records in another bucket and the user rebuilds the catalog of the signed-in bucket
- **THEN** the records of the other bucket are still in the local catalog
