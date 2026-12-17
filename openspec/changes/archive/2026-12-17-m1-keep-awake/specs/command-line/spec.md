## ADDED Requirements

### Requirement: Keep the computer awake during long commands
`icedepot archive FOLDER` SHALL keep the computer awake while it hashes the files and builds the plan, and again while it uploads, verifies, prints the report and saves the snapshot. It SHALL NOT keep it awake while it waits for the answer to the confirmation question. `icedepot archive FOLDER --dry-run` and `icedepot scan FOLDER --hash` SHALL keep it awake while they hash, and `icedepot rebuild-catalog` while it reads the bucket. Keep-awake SHALL NOT change any command's exit status.

#### Scenario: Archive on macOS or Windows
- **WHEN** the user runs `icedepot archive FOLDER` and confirms
- **THEN** the computer is kept awake while hashing and while uploading, not while the question waits for an answer

#### Scenario: Quick commands
- **WHEN** the user runs `icedepot scan FOLDER` without `--hash`, `icedepot report` or `icedepot status`
- **THEN** keep-awake is not used

### Requirement: Keep-awake line in the output
A command that keeps the computer awake SHALL print one line the first time: that the computer is kept awake until the command finishes, that the screen can still turn off and that closing a laptop's lid can still put it to sleep; or that IceDepot cannot keep the computer awake on this system. When keep-awake fails, the command SHALL print the reason. Both the not-available and the failed lines SHALL say to run the same command again if the computer goes to sleep.

#### Scenario: Kept awake
- **WHEN** keep-awake is turned on for `icedepot archive`
- **THEN** the output says once that the computer is kept awake until the command finishes

#### Scenario: Not available
- **WHEN** a long command runs on a system without keep-awake
- **THEN** the output says IceDepot cannot keep this computer awake and to run the same command again if it goes to sleep, and the command goes on

#### Scenario: Failed
- **WHEN** keep-awake fails to turn on
- **THEN** the output gives the reason and the same hint, and the command goes on
