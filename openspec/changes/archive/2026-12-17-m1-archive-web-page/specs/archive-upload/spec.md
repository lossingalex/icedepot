# Spec Delta

## MODIFIED Requirements

### Requirement: Stopping a run
When the user stops an archive (Ctrl+C in the terminal, or a stop check that the caller passes, such as the page's Stop button, checked before each file), IceDepot SHALL stop, keep every object already verified, write the manifest for them, finish the batch with a report that says it was stopped, and report the run as stopped. Ctrl+C stops at once; a stop check stops before the next file. Running the same archive again SHALL carry on with the files not yet archived.

#### Scenario: Stopped after the first file
- **WHEN** the user stops an archive of 3 files after the first is verified
- **THEN** the manifest lists that file, the batch is finished and marked as stopped, and the next run uploads only the other 2

#### Scenario: Stopped by a stop check
- **WHEN** the caller's stop check turns true after the first of 3 files
- **THEN** no other file is uploaded, the manifest lists the first file, and the result says the run was stopped
