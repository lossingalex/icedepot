## MODIFIED Requirements

### Requirement: Cost estimate contents
The printed estimate SHALL give the one-time upload cost with the number of requests and checks, the storage cost per month, the least storage charge for the 180-day minimum, the region and the date of the prices, and the number of thumbnails included.

#### Scenario: Estimate lines
- **WHEN** a dry run plans 2 small files in us-east-1
- **THEN** it prints the upload cost with 2 upload requests and 2 checks, the storage per month, the least storage charge, and the region and date of the prices

#### Scenario: Thumbnails counted
- **WHEN** a dry run plans one JPEG and one MP4
- **THEN** the estimate says it includes 3 thumbnails

## ADDED Requirements

### Requirement: Thumbnails in the archive summary
The summary of `icedepot archive FOLDER` SHALL give the number of thumbnails made and list every archived file whose thumbnail was not made, with the reason. A thumbnail not made SHALL NOT change the exit status.

#### Scenario: Thumbnail not made
- **WHEN** a damaged `broken.jpg` is archived with other files
- **THEN** the summary lists `broken.jpg` under files without a thumbnail, with the reason, and the command exits with status 0
