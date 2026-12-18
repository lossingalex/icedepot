# Spec Delta

## MODIFIED Requirements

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
