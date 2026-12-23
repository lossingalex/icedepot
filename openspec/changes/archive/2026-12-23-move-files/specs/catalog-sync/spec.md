## ADDED Requirements

### Requirement: A change during a sync is kept
Before a sync replaces the local records of a bucket, it SHALL check in the same transaction that they are still the ones it started from. When they changed meanwhile, such as by a move, it SHALL leave them as they are and say to sync again.

#### Scenario: Moved while downloading
- **WHEN** the user moves a folder while a sync downloads the other computer's catalog
- **THEN** the local catalog keeps the move, and the sync says that the catalog changed meanwhile
