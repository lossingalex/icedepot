# cost-estimate Specification

## Purpose

Estimates what an archive run will cost before anything is uploaded: the one-time upload requests, storage per month and the 180-day minimum charge of Deep Archive, from rates bundled for the bucket's region. Estimating reads nothing from AWS and changes nothing.

## Requirements

### Requirement: Price data file
The rates IceDepot uses for estimates SHALL live in one data file bundled with the app, with the date they were checked, where they came from, the currency, and the rates of each AWS region it covers under the region's code and name. Rates SHALL be read as exact decimals, not floating-point numbers.

#### Scenario: Rates checked on a date
- **WHEN** the app loads the price data file
- **THEN** it gets rates checked on 2026-12-17, including for us-east-1 $0.00099 per GB-month for Deep Archive storage and $0.05 per 1,000 Deep Archive PUT requests, and for ap-southeast-2 $0.002 and $0.06

#### Scenario: Broken data file
- **WHEN** the price data file lacks a rate or holds a value that is not a decimal number
- **THEN** loading it fails with an error that names the missing or bad entry

### Requirement: Rates in the data file
For each region, the data file SHALL hold these rates: Deep Archive storage and S3 Standard storage per GB-month; per 1,000 Deep Archive requests, the PUT and multipart-finish rate, the multipart-start and part rate, and the rate of other requests such as HeadObject; per 1,000 S3 Standard PUT requests; and, shared by all regions, the per-object overhead in KB at each storage rate and the minimum storage days of Deep Archive.

#### Scenario: Every rate present
- **WHEN** the bundled data file is loaded
- **THEN** every region it covers has each of these rates, with a value of zero or more, and the regions include us-east-1, ap-southeast-1 and ap-southeast-2

#### Scenario: S3 Standard PUT rates
- **WHEN** the bundled data file is loaded
- **THEN** the S3 Standard PUT rate is $0.005 per 1,000 in us-east-1 and $0.0055 in ap-southeast-2

### Requirement: Only files to upload are counted
The estimate SHALL count only the files the plan will upload, renamed files included. Files already archived, duplicates recorded as other paths, and files whose key is too long SHALL add nothing.

#### Scenario: Duplicates cost nothing
- **WHEN** a plan holds one file to upload, one file already archived and one duplicate of an archived file
- **THEN** the estimate counts one file and its bytes only

### Requirement: Upload requests
For each file to upload, the estimate SHALL count the requests the upload makes: one PUT when the file fits in one part (the part size the upload uses, 64 MiB or larger for very large files), otherwise one start of a multipart upload, one request per part and one finish. It SHALL add the checks (HeadObject) the archive makes: one after each upload, and one more before a multipart upload.

#### Scenario: Large file
- **WHEN** a plan uploads one file of 200 MiB
- **THEN** the estimate counts one start, 4 parts, one finish and two checks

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

### Requirement: Amounts shown to the cent
Amounts SHALL be shown in US dollars rounded up to the cent. An amount above zero and below one cent SHALL be shown as "under $0.01".

#### Scenario: Tiny amount
- **WHEN** the one-time cost is $0.0004
- **THEN** it is shown as "under $0.01"

#### Scenario: Rounded up
- **WHEN** the one-time cost is $1.021
- **THEN** it is shown as "$1.03"

### Requirement: Rates of the bucket's region
The estimate SHALL use the rates of the bucket's region and name that region and the date the prices were checked. When the data file has no rates for the region, IceDepot SHALL show no amounts: it SHALL say it has no prices for that region and that the bill is likely higher than in US East (N. Virginia).

#### Scenario: Bucket in Sydney
- **WHEN** the bucket's region is ap-southeast-2
- **THEN** the estimate uses the Asia Pacific (Sydney) rates and names that region

#### Scenario: Region without prices
- **WHEN** the bucket's region is af-south-1
- **THEN** no amount is shown and IceDepot says it has no prices for af-south-1

### Requirement: Estimating changes nothing
Building an estimate SHALL read no local file other than the bundled price data, SHALL write nothing and SHALL make no network call. Finding the bucket's region for a dry run reads only local settings.

#### Scenario: Estimate offline
- **WHEN** an estimate is built with every network call failing
- **THEN** the estimate is built and the plan's files are unchanged

### Requirement: Thumbnails in the estimate
For each file to upload, the estimate SHALL count by its extension, as the archive does, the thumbnails it will get: a photo or a PDF one S3 Standard upload of up to 50 KB, a video two uploads of up to 200 KB in all. Files of other kinds SHALL add no thumbnail.

#### Scenario: Photos and a video
- **WHEN** a plan uploads 2 JPEG photos, one MP4 video and one PDF
- **THEN** the estimate counts 5 thumbnail uploads and 350 KB of thumbnails

### Requirement: Previews in the estimate
For each file to upload, the estimate SHALL also count, by extension and preview choices, its previews: with photo previews on, a photo or PDF one S3 Standard upload of up to 100 KB at 512 pixels or 250 KB at 1024 pixels; with video clips on, a video one upload of up to 1.5 MB for a 5-second clip or 3 MB for a 10-second clip. Like thumbnails, they SHALL be counted at the S3 Standard rates and left out of the 180-day minimum. The estimate SHALL name the sizes it counts.

#### Scenario: Previews on
- **WHEN** a plan uploads 2 JPEG photos and one MP4 video with previews and clips on and the default choices
- **THEN** the estimate counts 3 preview uploads and 1.7 MB of previews (2 × 100 KB and 1.5 MB), besides the thumbnails, and names 512 px photos and 5-second clips

#### Scenario: Larger previews
- **WHEN** the same plan is estimated with 1024-pixel previews and 10-second clips
- **THEN** the estimate counts 3 preview uploads and 3.5 MB of previews (2 × 250 KB and 3 MB)

#### Scenario: Previews off
- **WHEN** the same plan is estimated with previews and clips off
- **THEN** the estimate counts no preview

### Requirement: Restore rates in the data file
For each region, the data file SHALL also hold: the Deep Archive retrieval fee per GB and the rate per 1,000 restore requests for the Bulk and Standard tiers, and the rate per GB of data transfer to the internet (the first paid tier). Shared by all regions, it SHALL hold the free data transfer to the internet per month in GB and the hours within which Bulk and Standard restores finish.

#### Scenario: us-east-1 restore rates
- **WHEN** the bundled data file is loaded
- **THEN** us-east-1 has a Bulk fee of $0.0025 per GB and $0.025 per 1,000 requests, a Standard fee of $0.02 per GB and $0.10 per 1,000 requests, and $0.09 per GB to the internet, and the free allowance is 100 GB per month

### Requirement: Restore estimate
A restore estimate SHALL add: the tier's retrieval fee for the total size, the tier's request rate for each file, the temporary copy at the S3 Standard storage rate for the chosen days (a month counted as 30 days), one GET request per file at the rate of other requests, and the internet transfer fee for the part of the total size above the free GB left this month (100 when not given).

#### Scenario: 5 GB folder
- **WHEN** 1,000 files of 5 GB in total are estimated in us-east-1 with Bulk and 7 days
- **THEN** the estimate is $0.0125 retrieval, $0.025 requests, about $0.0268 for the temporary copy, $0.0004 for downloads and nothing for transfer

#### Scenario: Above the free allowance
- **WHEN** 150 GB are estimated with 100 free GB left
- **THEN** 50 GB are charged at the internet rate

### Requirement: Restore time and offline estimate
A restore estimate SHALL give the time within which the files should be ready: 48 hours for Bulk, 12 for Standard. Estimating SHALL read no other file, write nothing and make no network call.

#### Scenario: Standard tier
- **WHEN** a basket is estimated with Standard
- **THEN** the files should be ready within 12 hours
