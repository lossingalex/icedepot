## MODIFIED Requirements

### Requirement: Already archived files are left out
A file SHALL be planned as already archived, and not uploaded, when the catalog holds a verified object in the plan's bucket with the same SHA-256 at the same collection and relative path, as its own path or as an alias. A verified object in another bucket, or in no recorded bucket, SHALL NOT count.

#### Scenario: Same folder archived twice
- **WHEN** every file of a folder is already in the catalog, verified in the plan's bucket, at the same paths with the same SHA-256
- **THEN** the plan uploads nothing and lists every file as already archived

#### Scenario: Archived in another bucket
- **WHEN** every file of a folder is verified in the bucket `icedepot-123456789012-us-east-1` and the plan is for `icedepot-123456789012-eu-west-1`
- **THEN** the plan uploads every file, under its usual key, and lists none as already archived or renamed

### Requirement: Duplicates of archived files become aliases
A non-empty file whose SHA-256 matches a verified object in the plan's bucket, at another path, SHALL NOT be uploaded. The plan SHALL record its path as an alias of that object, so it can be found under both paths.

#### Scenario: Copy of an archived photo
- **WHEN** `b.jpg` has the same content as the archived, verified object `data/photos/a.jpg` in the plan's bucket
- **THEN** the plan lists `b.jpg` as a duplicate of `data/photos/a.jpg`, to record as an alias, and does not upload it

#### Scenario: Object not verified yet
- **WHEN** the only object with the same SHA-256 has the status `uploading` or `missing`
- **THEN** the file is not treated as a duplicate of it

#### Scenario: Copy of a photo archived in another bucket
- **WHEN** `b.jpg` has the same content as a verified object in another bucket only
- **THEN** the plan uploads `b.jpg`

### Requirement: Never overwrite an archived key
When a file's key is already used in the plan's bucket by an object with different content, the plan SHALL give the file a new key by adding ` (2)` before its extension, or the next free number, never reusing a key held in that bucket or taken by another file of the batch. An unfinished or missing upload of the same content at the same path SHALL be planned again at its existing key. The plan SHALL list each renamed file with its new key.

#### Scenario: Different photo at an archived path
- **WHEN** `IMG_1.jpg` is planned and `data/photos/IMG_1.jpg` is in the plan's bucket with different content
- **THEN** its key is `data/photos/IMG_1 (2).jpg` and it is listed as renamed

#### Scenario: Next number already taken
- **WHEN** `IMG_1.jpg` and `IMG_1 (2).jpg` are in the plan's bucket with other content, and the folder holds a new `IMG_1.jpg`
- **THEN** its key is `data/photos/IMG_1 (3).jpg`

#### Scenario: Suffix would clash with a file of the batch
- **WHEN** the folder holds `IMG_1.jpg` and `IMG_1 (2).jpg`, and only `data/photos/IMG_1.jpg` is in the plan's bucket, with other content
- **THEN** `IMG_1 (2).jpg` keeps its own key, and `IMG_1.jpg` gets `data/photos/IMG_1 (3).jpg`

#### Scenario: Unfinished upload of the same file
- **WHEN** `data/photos/IMG_1.jpg` is in the plan's bucket with the status `uploading` and the same SHA-256 as the new `IMG_1.jpg`
- **THEN** the file is planned for upload at `data/photos/IMG_1.jpg`, not renamed

#### Scenario: Interrupted upload of a renamed file
- **WHEN** `data/photos/a (2).jpg` is in the plan's bucket for the path `a.jpg` with the status `uploading` or `missing` and the same SHA-256 as the new `a.jpg`
- **THEN** the file is planned for upload at `data/photos/a (2).jpg` again, not at a new number

#### Scenario: Name without an extension
- **WHEN** the file `README` gets a new key
- **THEN** the key ends with `README (2)`

#### Scenario: Key used in another bucket
- **WHEN** `data/photos/IMG_1.jpg` is in another bucket only, with different content
- **THEN** the new `IMG_1.jpg` keeps the key `data/photos/IMG_1.jpg`

## ADDED Requirements

### Requirement: A plan is made for one bucket
The plan SHALL be built for one bucket and SHALL name it. When no bucket is known, the plan SHALL name none and plan every file as if nothing were archived. The cost estimate of a plan SHALL count the uploads that plan's bucket needs.

#### Scenario: No bucket known
- **WHEN** a plan is built with no bucket known and the catalog holds verified objects for the folder's files
- **THEN** every file is planned for upload
