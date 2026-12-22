## MODIFIED Requirements

### Requirement: Stopping the server during a page run
When `icedepot serve` stops (Ctrl+C) while a page run is under way, it SHALL ask the run to stop after the current file and wait for it, so that its records are written and the archive lock released. It SHALL print that, and that Ctrl+C again quits at once. When a folder is only being read, it SHALL say that IceDepot goes on with it the next time it starts, and end within 10 seconds. A second Ctrl+C SHALL quit at once, saying what happens to the records and the lock.

#### Scenario: Ctrl+C during a page upload
- **WHEN** the user presses Ctrl+C in the terminal while the page uploads files
- **THEN** the upload ends after the current file with its manifest written and the lock released, and the terminal says the run stopped

#### Scenario: Ctrl+C twice
- **WHEN** the user presses Ctrl+C again while IceDepot waits for the run
- **THEN** IceDepot quits at once and says the next archive run finishes the records and the lock clears by itself

#### Scenario: Ctrl+C while a folder is read
- **WHEN** the user presses Ctrl+C while the page reads a folder and uploads nothing
- **THEN** IceDepot says it goes on with it the next time it starts, and stops
