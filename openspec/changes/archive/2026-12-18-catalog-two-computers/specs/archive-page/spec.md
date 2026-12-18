## MODIFIED Requirements

### Requirement: Plan before any upload
Submitting the folder form SHALL start a plan in the background (scan, hash and plan against the local catalog, as `icedepot archive --dry-run` does) and show its progress. When the sign-in is ready, the plan SHALL first sync the catalog with the bucket (specs/catalog-sync), as `icedepot archive` does; a sync that fails or is left for later SHALL be shown as a warning and the plan SHALL go on. Apart from that sync, it SHALL NOT upload or write anything to the bucket or the catalog.

#### Scenario: Plan runs
- **WHEN** the user submits a folder
- **THEN** the page shows the scan and hashing progress, and nothing is uploaded

#### Scenario: Files archived on the other computer
- **WHEN** computer A archived a folder and the user plans a copy of it on computer B's page while signed in
- **THEN** the plan syncs first and shows every file as already archived
