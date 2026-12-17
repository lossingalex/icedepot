## MODIFIED Requirements

### Requirement: Archive dry run
`icedepot archive FOLDER --dry-run` SHALL scan and hash the folder as `scan --hash` does, build the archive plan against the catalog, and print the plan's totals, the renamed files with their new keys and the files whose keys are too long. When the plan has files to upload, it SHALL then print the cost estimate: the one-time upload cost with the number of requests, the storage cost per month, the least the files cost for the 180-day minimum, the region and date of the prices, and that thumbnails are not included. It SHALL end with a line saying nothing was uploaded or changed. It SHALL make no AWS call and SHALL NOT create or change the catalog.

#### Scenario: First dry run
- **WHEN** the user runs `icedepot archive ~/Pictures/2019 --dry-run` with no catalog yet
- **THEN** it prints the number and size of files to upload, the cost estimate, says nothing was uploaded or changed, exits with status 0, and no catalog file is created

#### Scenario: Nothing to upload
- **WHEN** every file of the folder is already archived
- **THEN** the dry run prints no cost estimate

#### Scenario: Not enough space
- **WHEN** the cloud-only files do not fit in the free space
- **THEN** it exits with a non-zero status before reading any file, and prints the space needed and free

### Requirement: Archive confirmation
Before uploading, `icedepot archive FOLDER` SHALL print the cost estimate as the dry run does, then ask the user to confirm, naming the number and size of files to upload, the bucket, the estimated one-time cost and cost per month, and reminding that Deep Archive bills each file for at least 180 days. `--yes` SHALL skip the question. Without a yes, nothing SHALL be uploaded or written to the catalog.

#### Scenario: Question with the cost
- **WHEN** the user runs `icedepot archive FOLDER` with files to upload
- **THEN** the question names the estimated one-time cost and cost per month before the 180-day reminder

#### Scenario: User says no
- **WHEN** the user answers no
- **THEN** nothing is uploaded, the catalog is unchanged, and the command exits with a non-zero status

#### Scenario: Unattended run
- **WHEN** the user runs `icedepot archive FOLDER --yes`
- **THEN** it uploads without asking
