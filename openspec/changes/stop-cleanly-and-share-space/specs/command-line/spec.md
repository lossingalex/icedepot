## ADDED Requirements

### Requirement: Stopped by the system
When the system asks `icedepot serve` to stop (SIGTERM on macOS and Linux), it SHALL do the same as after Ctrl+C and exit with status 0. The system does not wait for ever: when the file under way has not ended after 60 seconds, IceDepot SHALL give the archive lock back and stop in the middle of that file.

#### Scenario: Logout during an upload
- **WHEN** the user logs out while the background service uploads a small file
- **THEN** that file is archived, the records are written, the lock is given back and the link file is emptied

#### Scenario: Very large file
- **WHEN** the file under way needs 10 more minutes
- **THEN** after 60 seconds the lock is given back and IceDepot stops, and archiving the folder again carries on

### Requirement: Stopping during a catalog sync or an audit
When `icedepot serve` stops while the page syncs the catalog or runs an audit, it SHALL say that it waits for that, not for an archive run.

#### Scenario: Ctrl+C during a sync
- **WHEN** the user presses Ctrl+C while the catalog is synced
- **THEN** the terminal says that a catalog sync or an audit is still going, and does not speak of an archive run
