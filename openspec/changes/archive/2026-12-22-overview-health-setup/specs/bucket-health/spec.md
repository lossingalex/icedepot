## ADDED Requirements

### Requirement: Health page
The local web interface SHALL have a health page at `/health` that joins, in this order, the sign-in (user, account, region, MFA, sign-in duration), the bucket checks, the catalog sync and the audit, with a button to check again. Without a usable sign-in it SHALL say what to do instead.

#### Scenario: Everything in one place
- **WHEN** the person is signed in and opens `/health`
- **THEN** the page shows who is signed in, every bucket check, the catalog sync with its button and the audit with its button

#### Scenario: Not signed in
- **WHEN** no session is found
- **THEN** the page shows the `aws login` command and a link to the setup page, and no check

## MODIFIED Requirements

### Requirement: Where results are shown
The health page and `icedepot status` SHALL show every health result, and the overview how many checks pass. `icedepot status` SHALL exit with status 0 when no check reports Problem, and 1 otherwise.

#### Scenario: Status command
- **WHEN** the person runs `icedepot status` with a healthy bucket
- **THEN** every check is listed as OK and the exit status is 0

