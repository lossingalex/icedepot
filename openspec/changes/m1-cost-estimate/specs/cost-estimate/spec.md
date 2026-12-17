## ADDED Requirements

### Requirement: Price data file
The rates IceDepot uses for estimates SHALL live in one data file bundled with the app, with the AWS region they are for, the date they were checked, where they came from and the currency. Rates SHALL be read as exact decimals, not floating-point numbers.

#### Scenario: Rates checked on a date
- **WHEN** the app loads the price data file
- **THEN** it gets the rates for us-east-1 checked on 2026-12-17, including $0.00099 per GB-month for Deep Archive storage and $0.05 per 1,000 Deep Archive PUT requests

#### Scenario: Broken data file
- **WHEN** the price data file lacks a rate or holds a value that is not a decimal number
- **THEN** loading it fails with an error that names the missing or bad entry

### Requirement: Rates in the data file
The data file SHALL hold these rates: Deep Archive storage and S3 Standard storage per GB-month; per 1,000 Deep Archive requests, the PUT and multipart-finish rate, the multipart-start and part rate, and the rate of other requests such as HeadObject; the per-object overhead in KB at each storage rate; and the minimum storage days of Deep Archive.

#### Scenario: Every rate present
- **WHEN** the bundled data file is loaded
- **THEN** each of these rates has a value of zero or more

### Requirement: Only files to upload are counted
The estimate SHALL count only the files the plan will upload, renamed files included. Files already archived, duplicates recorded as other paths, and files whose key is too long SHALL add nothing.

#### Scenario: Duplicates cost nothing
- **WHEN** a plan holds one file to upload, one file already archived and one duplicate of an archived file
- **THEN** the estimate counts one file and its bytes only

### Requirement: Upload requests
For each file to upload, the estimate SHALL count the requests the upload makes: one PUT when the file fits in one part (the part size the upload uses, 64 MiB or larger for very large files), otherwise one start of a multipart upload, one request per part and one finish. It SHALL add one check (HeadObject) per file.

#### Scenario: Large file
- **WHEN** a plan uploads one file of 200 MiB
- **THEN** the estimate counts one start, 4 parts, one finish and one check

### Requirement: One-time upload cost
The one-time cost SHALL be the PUT and finish requests at the Deep Archive PUT rate, the start and part requests at the part rate, and the checks at the other-requests rate.

#### Scenario: Small files
- **WHEN** a plan uploads 1,000 files of 5 MB
- **THEN** the estimate counts 1,000 PUT requests and 1,000 checks, and the one-time cost is $0.05 plus $0.0004

### Requirement: Storage per month
The estimate SHALL give the storage cost per month the files add: their bytes at the Deep Archive rate, plus for each file the overhead AWS bills for an archived object (8 KB at the S3 Standard rate and 32 KB at the Deep Archive rate). Sizes SHALL be converted with 1 GB = 10^9 bytes and 1 KB = 1,024 bytes, which errs on the high side since AWS counts a GB as 2^30 bytes.

#### Scenario: One gigabyte
- **WHEN** a plan uploads one file of 10^9 bytes
- **THEN** the storage per month is $0.00099 plus the overhead of one object

### Requirement: The 180-day minimum
The estimate SHALL give the least the files will cost in storage, since Deep Archive bills each file for at least 180 days even if it is deleted sooner: the storage per month times the minimum days divided by 30.

#### Scenario: Minimum charge
- **WHEN** the storage per month is $0.10
- **THEN** the estimate gives at least $0.60 for the first 180 days

### Requirement: Amounts shown to the cent
Amounts SHALL be shown in US dollars rounded up to the cent. An amount above zero and below one cent SHALL be shown as "under $0.01".

#### Scenario: Tiny amount
- **WHEN** the one-time cost is $0.0004
- **THEN** it is shown as "under $0.01"

#### Scenario: Rounded up
- **WHEN** the one-time cost is $1.021
- **THEN** it is shown as "$1.03"

### Requirement: Region of the prices
The estimate SHALL name the region and the date of the prices it used. When the bucket's region is known and differs from the region of the prices, the estimate SHALL say that prices in the bucket's region may differ.

#### Scenario: Bucket in another region
- **WHEN** the local settings give the region ap-southeast-1
- **THEN** the estimate says it uses US East (N. Virginia) prices and that prices in ap-southeast-1 may differ

### Requirement: Estimating changes nothing
Building an estimate SHALL read no local file other than the bundled price data, SHALL write nothing and SHALL make no network call.

#### Scenario: Estimate offline
- **WHEN** an estimate is built with every network call failing
- **THEN** the estimate is built and the plan's files are unchanged
