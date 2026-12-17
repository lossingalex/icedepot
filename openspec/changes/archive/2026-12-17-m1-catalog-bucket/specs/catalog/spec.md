## MODIFIED Requirements

### Requirement: Archived objects
The catalog SHALL record each archived object with its bucket and region, key, collection, relative path where the file was found (which differs from the key's path when the file was renamed to avoid an overwrite), size, SHA-256, modified time, storage class, S3 checksum, version ID, type, batch, source path, upload time and status (`uploading`, `verified` or `missing`). Keys SHALL be unique within a bucket.

#### Scenario: Look up by content
- **WHEN** an object with a given SHA-256 is recorded as verified in a bucket
- **THEN** a lookup by that SHA-256 in that bucket returns it, with its key

#### Scenario: Same key twice
- **WHEN** code records a second object with a key the catalog already holds in the same bucket
- **THEN** the write fails and the first record is unchanged

## ADDED Requirements

### Requirement: Objects belong to a bucket
The catalog SHALL find objects by key, path, SHA-256 and key prefix within one bucket only. The same key MAY be recorded once in each bucket. A lookup for no bucket SHALL find nothing.

#### Scenario: Other bucket
- **WHEN** an object is verified in the bucket `icedepot-123456789012-us-east-1`
- **THEN** a lookup by its SHA-256 or key in `icedepot-123456789012-eu-west-1` returns nothing

#### Scenario: Same key in another bucket
- **WHEN** `data/photos/a.jpg` is recorded in one bucket and then in another
- **THEN** both are recorded, each with its own bucket and region

### Requirement: Catalog version 4
Catalog version 4 SHALL add the bucket and the region to objects and make keys unique per bucket. Upgrading a version 3 catalog SHALL keep every object, alias, media and thumbnail record and give each object the bucket of its batch, with the region read from IceDepot's bucket name. An object whose batch has no bucket SHALL keep no bucket, and SHALL NOT count as archived in any bucket.

#### Scenario: Upgrade from version 3
- **WHEN** a version 3 catalog with a verified object whose batch was in the bucket `icedepot-123456789012-us-east-1` is opened for writing
- **THEN** it is at version 4, and the object, its alias, media and thumbnail are still there, with the bucket `icedepot-123456789012-us-east-1` and the region `us-east-1`

#### Scenario: Object from a version 1 batch
- **WHEN** a catalog upgraded from version 1 holds a verified object whose batch has no bucket
- **THEN** after the upgrade to version 4 the object has no bucket, and a lookup in any bucket does not return it

### Requirement: Bucket of the last archive
The catalog SHALL give the bucket of the most recently started batch that recorded one, or nothing when no batch did.

#### Scenario: Two buckets used
- **WHEN** a batch was started in the bucket `A` and a later batch in the bucket `B`
- **THEN** the bucket of the last archive is `B`
