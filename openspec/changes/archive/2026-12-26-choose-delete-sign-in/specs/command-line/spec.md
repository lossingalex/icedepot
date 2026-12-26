## ADDED Requirements

### Requirement: Delete sign-in command
`icedepot delete-sign-in` SHALL print how old the sign-in with MFA may be for a delete (specs/delete-sign-in). With `1`, `3`, `7`, `14`, `30` or `session` it SHALL change it. When nothing could be shown or changed it SHALL say why and exit with a non-zero status.

#### Scenario: Change it
- **WHEN** the user runs `icedepot delete-sign-in 7` just after a sign-in with MFA
- **THEN** it says that deleting needs a sign-in with MFA in the last 7 days

#### Scenario: Not a choice
- **WHEN** the user runs `icedepot delete-sign-in 365`
- **THEN** it lists the choices, changes nothing and exits with a non-zero status
