## MODIFIED Requirements

### Requirement: Rates in the data file
For each region, the data file SHALL hold these rates: Deep Archive storage and S3 Standard storage per GB-month; per 1,000 Deep Archive requests, the PUT and multipart-finish rate, the multipart-start and part rate, and the rate of other requests such as HeadObject; per 1,000 S3 Standard PUT requests; and, shared by all regions, the per-object overhead in KB at each storage rate and the minimum storage days of Deep Archive.

#### Scenario: Every rate present
- **WHEN** the bundled data file is loaded
- **THEN** every region it covers has each of these rates, with a value of zero or more, and the regions include us-east-1, ap-southeast-1 and ap-southeast-2

#### Scenario: S3 Standard PUT rates
- **WHEN** the bundled data file is loaded
- **THEN** the S3 Standard PUT rate is $0.005 per 1,000 in us-east-1 and $0.0055 in ap-southeast-2

### Requirement: One-time upload cost
The one-time cost SHALL be the PUT and finish requests at the Deep Archive PUT rate, the start and part requests at the part rate, the checks at the other-requests rate, and the thumbnail uploads at the S3 Standard PUT rate.

#### Scenario: Small files
- **WHEN** a plan uploads 1,000 files of 5 MB that are not photos or videos
- **THEN** the estimate counts 1,000 PUT requests and 1,000 checks, and the one-time cost is $0.05 plus $0.0004

### Requirement: Storage per month
The estimate SHALL give the storage cost per month the files add: their bytes at the Deep Archive rate, plus for each file the overhead AWS bills for an archived object (8 KB at the S3 Standard rate and 32 KB at the Deep Archive rate), plus the thumbnails' bytes at the S3 Standard rate. Sizes SHALL be converted with 1 GB = 10^9 bytes and 1 KB = 1,024 bytes, which errs on the high side since AWS counts a GB as 2^30 bytes.

#### Scenario: One gigabyte
- **WHEN** a plan uploads one file of 10^9 bytes that is not a photo or video
- **THEN** the storage per month is $0.00099 plus the overhead of one object

### Requirement: The 180-day minimum
The estimate SHALL give the least the files will cost in storage, since Deep Archive bills each file for at least 180 days even if it is deleted sooner: the Deep Archive storage per month, overhead included and thumbnails left out, times the minimum days divided by 30.

#### Scenario: Minimum charge
- **WHEN** the Deep Archive storage per month is $0.10
- **THEN** the estimate gives at least $0.60 for the first 180 days

## ADDED Requirements

### Requirement: Thumbnails in the estimate
For each file to upload, the estimate SHALL count by its extension, as the archive does, the thumbnails it will get: a photo one S3 Standard upload of up to 50 KB, a video two uploads of up to 200 KB in all. Files of other kinds SHALL add no thumbnail.

#### Scenario: Photos and a video
- **WHEN** a plan uploads 2 JPEG photos, one MP4 video and one PDF
- **THEN** the estimate counts 4 thumbnail uploads and 300 KB of thumbnails
