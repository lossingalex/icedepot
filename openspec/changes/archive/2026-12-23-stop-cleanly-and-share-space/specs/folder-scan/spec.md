## ADDED Requirements

### Requirement: Dates that cannot be saved
A file whose modified time does not fit in 64 bits of nanoseconds (before 1677 or after 2262) SHALL be listed as one that cannot be read, with the reason, and the scan SHALL go on with the rest.

#### Scenario: A damaged date on a network drive
- **WHEN** one file of a folder has a modified time in the year 2500
- **THEN** it is listed with "its modified time is not a real date", and the other files are planned

### Requirement: Paths the system refuses
When the system refuses to say what a chosen path is (no permission, a name that is too long, a network share that went away), IceDepot SHALL refuse the path with the reason, on the page and in the terminal, and read nothing.

#### Scenario: A folder inside one without permission
- **WHEN** the user types the path of a folder inside another one they may not read
- **THEN** the form is shown again with the path and "cannot be read"
