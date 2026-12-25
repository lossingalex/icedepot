# home-page Specification (delta)

## ADDED Requirements

### Requirement: Reminder of an upload that was cut off
The to do list SHALL keep an upload that ended without its last step, for a folder still on this computer, until the next archive run on that bucket, also when a sync has finished the records of the run meanwhile.

#### Scenario: First page after a power cut
- **WHEN** the power goes in the middle of an upload, and IceDepot is opened again
- **THEN** the sync finishes the records of the run, and the list still says that the upload ended early

#### Scenario: Archived again
- **WHEN** the person then archives the same folder again
- **THEN** the list no longer names it
