## MODIFIED Requirements

### Requirement: Safe file
A local file SHALL be listed as safe to delete only when the catalog holds a verified object in the current bucket for its collection and relative path, as the object's own path or as an alias, and the file's current size and modified time equal a value recorded for that path (at upload, or last confirmed by hash). When several objects are recorded at the path, any one in the current bucket that matches SHALL do. The report SHALL name the bucket it checked.

#### Scenario: Archived and untouched
- **WHEN** `a.jpg` was archived and verified in the current bucket, and its size and modified time have not changed
- **THEN** the report lists `a.jpg` as safe to delete, with its archive key

#### Scenario: Edited after archiving
- **WHEN** `a.jpg` was archived and then edited, so its modified time changed
- **THEN** the report lists `a.jpg` as not safe, changed since it was archived

#### Scenario: Never archived
- **WHEN** `b.jpg` has no verified object in the catalog
- **THEN** the report lists `b.jpg` as not safe, not archived

#### Scenario: Upload not verified
- **WHEN** the only object recorded for `c.jpg` is `uploading` or `missing`
- **THEN** the report lists `c.jpg` as not safe, not archived

#### Scenario: Folder listing out of date
- **WHEN** the folder listing gives the recorded size and modified time, but the file itself, read again just before the decision, has another modified time or is gone
- **THEN** the report lists the file as not safe

#### Scenario: Found through an alias
- **WHEN** `copy/a.jpg` was recorded as an alias of a verified object in the current bucket with its modified time, and it has not changed
- **THEN** the report lists `copy/a.jpg` as safe to delete, with the object's key

#### Scenario: No bucket known
- **WHEN** the report is made with no current bucket known
- **THEN** no file is listed as safe

## ADDED Requirements

### Requirement: Archived in another bucket
A file whose only verified objects are in another bucket, or in no recorded bucket, SHALL be listed as not safe, archived in another bucket only, with the bucket names (or that the bucket was not recorded) and the advice to archive the folder again in the current bucket.

#### Scenario: Bucket changed
- **WHEN** `a.jpg` was archived and verified in the bucket `icedepot-123456789012-us-east-1`, is unchanged, and the current bucket is `icedepot-123456789012-eu-west-1`
- **THEN** the report lists `a.jpg` as not safe, archived only in `icedepot-123456789012-us-east-1`, and the folder is not safe to delete

#### Scenario: Bucket not recorded
- **WHEN** the only verified object for `a.jpg` has no bucket (from a catalog version 1 batch)
- **THEN** the report lists `a.jpg` as not safe and says its bucket was not recorded
