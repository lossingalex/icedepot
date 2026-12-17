## MODIFIED Requirements

### Requirement: Restore notification
The template SHALL send `s3:ObjectRestore:Completed` events under `data/` to a small inline Python Lambda function that may list, read and write under `_restores/` and publish to one SNS topic, with no access to `data/`, and SHALL subscribe the owner email to that topic.

#### Scenario: Notification wiring
- **WHEN** the stack is deployed
- **THEN** the bucket notifies the function on restore completion under `data/`, the function has only those rights, and the owner email is subscribed to the topic

#### Scenario: One email per basket
- **WHEN** the last file of a restore basket finishes restoring, even if two events arrive at once
- **THEN** exactly one summary is published for that basket, guarded by writing `<basket-id>.sent` only if it is absent

#### Scenario: Sent baskets are skipped
- **WHEN** a restore event arrives and a basket already has its "sent" marker
- **THEN** the function skips that basket without reading its basket file or writing a marker

#### Scenario: Files ready when asked
- **WHEN** a basket's other files already have markers written by IceDepot and the event for its last file arrives
- **THEN** the summary is published

#### Scenario: Never reads archived files
- **WHEN** the function handles any event
- **THEN** it makes no request under `data/`, and its role allows none

## ADDED Requirements

### Requirement: Ready markers
For each restore event the function SHALL write the marker `_restores/<basket-id>/ready/<SHA-256 hex of the key>` in every basket without a `.sent` file whose basket file lists the key, and SHALL publish one summary for a basket once every key it lists has a marker.

#### Scenario: Marker per restored file
- **WHEN** one file of a two-file basket is restored
- **THEN** that basket has one marker and no summary is published

### Requirement: Restore summary
The summary SHALL have the subject "IceDepot: your restored files are ready" and SHALL say how many files the basket holds and, when the basket file gives it, their total size. It SHALL say to open IceDepot and go to Restore, and SHALL name the first five files (key without `data/`) and how many more there are.

#### Scenario: Summary content
- **WHEN** a basket of 2 files, 3.4 GB and 7 days is ready
- **THEN** the email says "All 2 files of restore basket <id> are ready to download (3.4 GB).", gives the download-before date, and names both files

### Requirement: Download-before date
When the basket file gives the number of days, the summary SHALL say for how many days AWS keeps the restored copies and the date (UTC) before which to download them, estimated as the first marker's date plus the days, rounded up to the next midnight UTC.

#### Scenario: Date from the first marker
- **WHEN** the first marker was written on 2026-12-17 at 15:30 UTC and the basket asks for 7 days
- **THEN** the summary says to download them before about 2026-12-25 (UTC)

### Requirement: Inline code size
The function's inline code SHALL stay within CloudFormation's limit for inline code.

#### Scenario: Inline code size
- **WHEN** the template is read
- **THEN** the function's inline code is at most 4,096 characters, CloudFormation's limit
