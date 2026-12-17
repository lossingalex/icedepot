## MODIFIED Requirements

### Requirement: Aliases
The catalog SHALL record other paths where the content of an archived object was found, as aliases: the object, the collection, the relative path, the batch and the modified time of the file found there. The same path SHALL be recorded at most once per object. Looking up a collection and relative path SHALL return every object recorded there, as its own path or as an alias, because a path can hold different content over time.

#### Scenario: Path found through an alias
- **WHEN** `photos/b.jpg` is recorded as an alias of the object `data/photos/a.jpg`
- **THEN** looking up collection `photos` and path `b.jpg` returns that object

#### Scenario: Recorded time of an alias
- **WHEN** `photos/b.jpg` is recorded as an alias with the modified time of the file found there
- **THEN** looking up that path returns the object with that alias's modified time, not the object's own

### Requirement: Batches
The catalog SHALL record each archive batch with its ID, source folder, collection, bucket, start and finish times, file count, total bytes and report.

#### Scenario: Batch recorded
- **WHEN** a batch is started for the folder `/Users/me/Pictures/x`, the collection `photos` and the bucket `icedepot-123456789012-us-east-1`
- **THEN** the catalog returns that batch by its ID with its source, collection, bucket and start time

## ADDED Requirements

### Requirement: Catalog version 2
Catalog version 2 SHALL add the bucket to batches, the modified time to aliases, and the modified time last confirmed by hash to objects. Upgrading a version 1 catalog SHALL keep every record and leave those values empty on existing rows.

#### Scenario: Upgrade from version 1
- **WHEN** a version 1 catalog with one batch and one alias is opened for writing
- **THEN** it is at version 2, the batch and alias are still there, and their bucket and modified time are empty

### Requirement: Confirmed modified times
The catalog SHALL record a modified time confirmed by hash for a path of a verified object: it SHALL replace the alias's modified time for an alias, and SHALL set the object's last confirmed time for its own path without changing the modified time recorded at upload. Looking up the path SHALL return both times.

#### Scenario: Own path confirmed
- **WHEN** a new modified time is confirmed for the own path of `data/photos/a.jpg`
- **THEN** looking up `photos/a.jpg` returns the upload time and the confirmed time, and the object's upload time is unchanged
