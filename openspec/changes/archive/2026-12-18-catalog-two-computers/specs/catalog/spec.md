## ADDED Requirements

### Requirement: Replacing one bucket's records
IceDepot SHALL be able to replace only the records of one bucket in the open catalog with another catalog's records of that bucket, in one transaction: objects of that bucket with their aliases, media and thumbnails, and batches of that bucket no kept record uses. Records of other buckets, and objects with no bucket, SHALL be kept. A replaced object SHALL keep its id when that id is free, and get a new id otherwise.

#### Scenario: One bucket replaced
- **WHEN** the local catalog holds `a.jpg` in bucket `A` and `x.jpg` in bucket `X`, and its records of bucket `A` are replaced by a catalog holding `a.jpg` and `b.jpg` in `A` and `y.jpg` in `X`
- **THEN** the local catalog holds `a.jpg` and `b.jpg` in `A`, with their media and thumbnails, and `x.jpg` in `X`, and not `y.jpg`

### Requirement: One bucket's part of the catalog
IceDepot SHALL be able to copy the records of one bucket into a new in-memory catalog at the current schema version: that bucket's objects with their ids, aliases, media and thumbnails, and the batches of that bucket or used by those records. Two catalogs with the same records of that bucket SHALL give the same bytes, whatever other buckets they hold.

#### Scenario: Other bucket left out
- **WHEN** a catalog holding `a.jpg` in bucket `A` and `x.jpg` in bucket `X` is copied for bucket `A`
- **THEN** the copy holds `a.jpg` with its alias, media and thumbnail, and its batch, and nothing of bucket `X`

#### Scenario: Same bytes
- **WHEN** an object is added to bucket `X` in a catalog
- **THEN** the copy of that catalog for bucket `A` has the same bytes as before
