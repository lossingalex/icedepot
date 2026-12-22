## ADDED Requirements

### Requirement: Ticked files are the files shown
The tick boxes of the grids and the button of a file's page SHALL name each file by its key, SHA-256 and size. A file no longer recorded with that content SHALL NOT be added to the restore basket.

#### Scenario: Sync while files are ticked
- **WHEN** the user ticks `a.jpg`, a sync then gives its catalog id to `b.jpg`, and the user adds the ticked files
- **THEN** the basket holds `a.jpg` and not `b.jpg`
