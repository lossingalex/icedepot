## ADDED Requirements

### Requirement: Lock sign
While another run holds the archive lock, the frame of every page SHALL show "Archive locked" and the name of its computer, linked to the unlock page. It SHALL NOT show the lock of this app's own work, nor an expired one. No page SHALL wait for it: it comes with the look at AWS of the overview and the health page, and a page opened a minute or more after the last read SHALL start a new read in the background, for the next page.

#### Scenario: Locked by another computer
- **WHEN** `laptop` holds the lock and the user opens the overview, then the library
- **THEN** both show "Archive locked by laptop", on the overview once AWS has answered

#### Scenario: This app is uploading
- **WHEN** an upload of this app is under way
- **THEN** no page says the archive is locked
