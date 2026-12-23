## ADDED Requirements

### Requirement: The service has time to stop
The LaunchAgent SHALL give IceDepot 90 seconds to stop. Before it loads the service again or removes it, `icedepot service` SHALL wait until the running one has ended, for 90 seconds at most.

#### Scenario: Install again during an upload
- **WHEN** the user runs `icedepot service install` while the service uploads a file
- **THEN** the file is ended, the lock is given back, the old service ends, and then the new one is loaded
