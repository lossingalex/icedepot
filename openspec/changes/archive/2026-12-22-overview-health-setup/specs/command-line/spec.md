## MODIFIED Requirements

### Requirement: Status command
`icedepot status` SHALL print how much is archived when the local catalog lists files, who is signed in and the bucket health results, and exit with status 0 when no check reports Problem and 1 otherwise.

#### Scenario: Not signed in
- **WHEN** no AWS session is found
- **THEN** `icedepot status` says so, prints the sign-in steps and exits with status 1

#### Scenario: Archive on this computer
- **WHEN** the local catalog lists 74 files and the user runs `icedepot status` without a sign-in
- **THEN** it first prints the 74 files, their size and what they cost a month

