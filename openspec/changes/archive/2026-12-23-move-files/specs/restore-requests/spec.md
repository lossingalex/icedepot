## ADDED Requirements

### Requirement: Folders of a basket
A file SHALL go into the basket with the place where it is shown at that moment, and SHALL be downloaded there. Moving it later SHALL NOT change a basket that holds it already.

#### Scenario: Moved after the request
- **WHEN** the restore of `Family/a.jpg` is requested, then the file is moved to `Trips/a.jpg`
- **THEN** the download of that restore saves it as `Family/a.jpg`
