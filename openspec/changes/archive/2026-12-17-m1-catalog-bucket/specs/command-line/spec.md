## ADDED Requirements

### Requirement: Bucket of the dry run and the report
`icedepot archive --dry-run` SHALL plan for the bucket the next archive would use: the account of the last bucket archived to, in the region IceDepot signs in to. `icedepot report` SHALL check against the last bucket archived to on this computer. Both SHALL print that bucket, or say that no bucket is known yet, without any AWS call.

#### Scenario: Region changed
- **WHEN** the folder was archived in `icedepot-123456789012-us-east-1` and the region is now set to `eu-west-1`
- **THEN** the dry run plans for `icedepot-123456789012-eu-west-1` and lists every file to upload

#### Scenario: Report names its bucket
- **WHEN** the user runs `icedepot report ~/Pictures/2019` after archiving that folder
- **THEN** it names the bucket it checked and says the whole folder is safe to delete

#### Scenario: First dry run
- **WHEN** the user runs `icedepot archive FOLDER --dry-run` with no catalog yet
- **THEN** it says no bucket is known yet and plans every file for upload
