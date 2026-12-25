## MODIFIED Requirements

### Requirement: Filters
A search SHALL accept these filters, all optional and combined with each other and with the words: type (`photo`, `video`, `other`, one or more), date range (first and last day, inclusive), size range (smallest and largest, inclusive), camera (part of the camera name, any case), folder (its path, with the folders below it), and status (`verified`, `uploading`, `missing`; `verified` when not given).

#### Scenario: Photos of one year
- **WHEN** the user searches with the type `photo` and the dates 2019-01-01 to 2019-12-31
- **THEN** only photos captured in 2019 are found

#### Scenario: Large videos
- **WHEN** the user searches with the type `video` and a smallest size of 100 MB
- **THEN** only videos of 100 MB or more are found

#### Scenario: Not verified
- **WHEN** a file was uploaded but not verified
- **THEN** a search without a status filter does not find it, and a search with the status `uploading` does

#### Scenario: Wrong filter value
- **WHEN** a search asks for the type `song` or a last day before its first day
- **THEN** it fails with a message that names the wrong value, and nothing is searched

### Requirement: Search command options
`icedepot search` SHALL take the filters as options (`--type`, `--from`, `--to`, `--min-size`, `--max-size`, `--camera`, `--folder`, `--status`), and `--sort`, `--limit`, `--offset`, `--bucket` and `--json` (the results as JSON). Sizes SHALL accept a number of bytes or units such as `500KB`, `10MB` or `1.5GB` (1 KB = 1,000 bytes).

#### Scenario: JSON output
- **WHEN** the user runs `icedepot search beach --json`
- **THEN** it prints JSON with the bucket, the total and the files found, and nothing else
