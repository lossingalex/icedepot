## ADDED Requirements

### Requirement: Stopping the server during a page run
When `icedepot serve` stops (Ctrl+C) while a page run is under way, it SHALL ask the run to stop after the current file and wait for it, so that the manifest is written, the batch finished and the archive lock released. It SHALL print that it waits and that Ctrl+C again quits at once. A second Ctrl+C SHALL quit at once, saying that the next archive run finishes the records and that the lock clears by itself.

#### Scenario: Ctrl+C during a page upload
- **WHEN** the user presses Ctrl+C in the terminal while the page uploads files
- **THEN** the upload ends after the current file with its manifest written and the lock released, and the terminal says the run stopped

#### Scenario: Ctrl+C twice
- **WHEN** the user presses Ctrl+C again while IceDepot waits for the run
- **THEN** IceDepot quits at once and says the next archive run finishes the records and the lock clears by itself

### Requirement: Unfinished runs in the archive output
`icedepot archive FOLDER` SHALL say which earlier runs it finished (see archive-upload, "Finish runs left unfinished") and which it could not, also when there is nothing to upload.

#### Scenario: Earlier run finished
- **WHEN** an earlier run was closed before its last step and the user archives a folder with nothing left to upload
- **THEN** the output says the records of 1 earlier run were finished
