# archive-plan Specification

## Purpose

Defines how IceDepot turns the hashed files of a chosen folder into an archive plan: the S3 key of each file, which files are already archived or are duplicates recorded as other paths, which are renamed so no archived object is overwritten, and which cannot be archived.

## Requirements

### Requirement: Keys keep the original path
The key of a file to upload SHALL be `data/<collection>/<relative path>`, with `/` separators, normalized to Unicode NFC. Characters that are not allowed in Windows file names SHALL be kept in the key.

#### Scenario: File in a subfolder
- **WHEN** the file `Koh Samui/IMG_4821.HEIC` is planned in the collection `photos-2019`
- **THEN** its key is `data/photos-2019/Koh Samui/IMG_4821.HEIC`

### Requirement: Collection names
The collection name SHALL default to the name of the chosen folder as given (not the target of a link), in NFC form. A name that is empty, `.` or `..`, longer than 255 bytes in UTF-8, holds `/`, `\`, control or invisible formatting characters or line breaks, or starts or ends with any whitespace, SHALL be refused with a message that says why.

#### Scenario: Default name
- **WHEN** the user plans the folder `/Users/me/Pictures/photos-2019` without a collection name
- **THEN** the collection is `photos-2019`

#### Scenario: Linked folder
- **WHEN** the chosen folder `Trips 2019` is a link to a folder named `real-name`
- **THEN** the collection is `Trips 2019`

#### Scenario: Invisible character
- **WHEN** the user gives a collection name holding a zero-width space
- **THEN** the plan is refused with a message about invisible characters

#### Scenario: Name with a slash
- **WHEN** the user gives the collection name `2019/trips`
- **THEN** the plan is refused with a message that a collection name cannot hold `/`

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

### Requirement: Duplicates inside the batch become aliases
A non-empty file whose content appears earlier in the same folder (in scan order) SHALL NOT be uploaded. The plan SHALL record its path as an alias of the first file with that content.

#### Scenario: Two copies in one folder
- **WHEN** `a.jpg` and `copy/a.jpg` have the same content and neither is archived
- **THEN** `a.jpg` is uploaded and `copy/a.jpg` is listed as a duplicate of it, to record as an alias

### Requirement: Empty files are never duplicates
Empty files SHALL NOT be treated as duplicates, inside the batch or of archived objects, because they all share one SHA-256.

#### Scenario: Two empty files
- **WHEN** a folder holds two empty files and neither is archived
- **THEN** both are planned for upload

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

### Requirement: Key length limit
A file whose key would be longer than 1,024 bytes in UTF-8 SHALL NOT be archived. The plan SHALL list it with that reason.

#### Scenario: Very long path
- **WHEN** a file's key would be 1,025 bytes long
- **THEN** the plan lists it as not archived because the key is too long

### Requirement: Plan totals
The plan SHALL give the number of files and bytes to upload, the number of files already archived, and the number and bytes of duplicates of archived files and of duplicates inside the batch.

#### Scenario: Mixed folder
- **WHEN** a folder holds one new file of 10 bytes, one already archived file and one duplicate of it
- **THEN** the plan reports 1 file and 10 bytes to upload, 1 already archived and 1 duplicate

### Requirement: Planning changes nothing
Building a plan SHALL NOT change any local file, SHALL NOT write to the catalog and SHALL make no network call.

#### Scenario: Plan then check
- **WHEN** a plan is built for a folder
- **THEN** the folder's files and the catalog file are unchanged

### Requirement: A plan is made for one bucket
The plan SHALL be built for one bucket and SHALL name it. When no bucket is known, the plan SHALL name none and plan every file as if nothing were archived. The cost estimate of a plan SHALL count the uploads that plan's bucket needs.

#### Scenario: No bucket known
- **WHEN** a plan is built with no bucket known and the catalog holds verified objects for the folder's files
- **THEN** every file is planned for upload
