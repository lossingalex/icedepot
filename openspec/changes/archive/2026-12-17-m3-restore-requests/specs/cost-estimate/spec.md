## ADDED Requirements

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
