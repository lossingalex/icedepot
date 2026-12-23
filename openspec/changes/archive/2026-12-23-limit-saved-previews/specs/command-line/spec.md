## ADDED Requirements

### Requirement: Settings command
`icedepot settings` SHALL print how much room the saved previews take, their limit and their folder. `--preview-limit GB` SHALL save a new limit, a whole number from 1 to 1,000, and make room at once when the saved previews take more. Another value SHALL be refused with status 1 and change nothing. The command SHALL make no AWS call.

#### Scenario: Change the limit
- **WHEN** the user runs `icedepot settings --preview-limit 10`
- **THEN** the limit is 10 GB from now on, also for the web app that is already running

#### Scenario: Refused limit
- **WHEN** the user runs `icedepot settings --preview-limit 0`
- **THEN** the command names the range, exits with status 1, and the limit is unchanged
