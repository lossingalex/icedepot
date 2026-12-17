## MODIFIED Requirements

### Requirement: Archive confirmation
Before uploading, `icedepot archive FOLDER` SHALL print the cost estimate as the dry run does, then ask the user to confirm, naming the number and size of files to upload, the bucket, the estimated one-time cost and cost per month (or that no estimate is available), and reminding that Deep Archive bills each file for at least 180 days. `--yes` SHALL skip the question. Without a yes, nothing SHALL be uploaded or written to the catalog.

#### Scenario: Question with the cost
- **WHEN** the user runs `icedepot archive FOLDER` with files to upload
- **THEN** the question names the estimated one-time cost and cost per month before the 180-day reminder

#### Scenario: Question without an estimate
- **WHEN** the price data cannot be read or has no rates for the bucket's region
- **THEN** the question says the cost estimate is not available before the 180-day reminder

#### Scenario: User says no
- **WHEN** the user answers no
- **THEN** nothing is uploaded, the catalog is unchanged, and the command exits with a non-zero status

#### Scenario: Unattended run
- **WHEN** the user runs `icedepot archive FOLDER --yes`
- **THEN** it uploads without asking

## ADDED Requirements

### Requirement: Cost estimate in the archive output
`icedepot archive FOLDER`, with or without `--dry-run`, SHALL print the cost estimate after the plan when the plan has files to upload, at the rates of the bucket's region: the region the archive signs in to (the local settings, then the AWS CLI's saved region, then us-east-1). The dry run SHALL find that region from local settings only. When no estimate can be made, it SHALL say why instead. It SHALL print no estimate when there is nothing to upload.

#### Scenario: First dry run
- **WHEN** the user runs `icedepot archive ~/Pictures/2019 --dry-run` with no catalog yet
- **THEN** the cost estimate follows the plan, before the line saying nothing was uploaded or changed

#### Scenario: Nothing to upload
- **WHEN** every file of the folder is already archived
- **THEN** no cost estimate is printed

#### Scenario: Region from the AWS CLI
- **WHEN** IceDepot's settings name no region and the AWS CLI's saved region is ap-southeast-1
- **THEN** the dry run's estimate uses the Asia Pacific (Singapore) rates

### Requirement: Cost estimate contents
The printed estimate SHALL give the one-time upload cost with the number of requests and checks, the storage cost per month, the least storage charge for the 180-day minimum, the region and the date of the prices, and that thumbnails are not included.

#### Scenario: Estimate lines
- **WHEN** a dry run plans 2 small files in us-east-1
- **THEN** it prints the upload cost with 2 upload requests and 2 checks, the storage per month, the least storage charge, and the region and date of the prices
