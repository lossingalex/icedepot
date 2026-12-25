## MODIFIED Requirements

### Requirement: Keys keep the original path
The key of a file to upload SHALL be `data/<folder of the archive>/<path in the chosen folder>` (specs/archive-folders), with `/` separators, normalized to Unicode NFC. Characters that are not allowed in Windows file names SHALL be kept in the key.

#### Scenario: File in a subfolder
- **WHEN** the file `Koh Samui/IMG_4821.HEIC` is planned into the folder `photos-2019`
- **THEN** its key is `data/photos-2019/Koh Samui/IMG_4821.HEIC`

### Requirement: Already archived files are left out
A file SHALL be planned as already archived, and not uploaded, when the catalog holds a verified object in the plan's bucket with the same SHA-256 at the place the file is planned for, as its own path or as an alias. A verified object in another bucket, or in no recorded bucket, SHALL NOT count.

#### Scenario: Same folder archived twice
- **WHEN** every file of a folder is already in the catalog, verified in the plan's bucket, at the same paths with the same SHA-256
- **THEN** the plan uploads nothing and lists every file as already archived

#### Scenario: Archived in another bucket
- **WHEN** every file of a folder is verified in the bucket `icedepot-123456789012-us-east-1` and the plan is for `icedepot-123456789012-eu-west-1`
- **THEN** the plan uploads every file, under its usual key, and lists none as already archived or renamed

## REMOVED Requirements

### Requirement: Collection names
**Reason**: The folder of the archive is a path of one or more names, no longer one name.
**Migration**: See "Folder path in the archive" and "The name of the chosen folder" in specs/archive-folders. A single name means what it meant.
