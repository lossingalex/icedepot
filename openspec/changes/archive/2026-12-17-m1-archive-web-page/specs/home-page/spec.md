# Spec Delta

## MODIFIED Requirements

### Requirement: Home page content
The home page SHALL show the name IceDepot, the installed version, the pre-alpha status ("not ready for real data yet"), the statement that IceDepot never deletes, moves or trashes local files, a link to the archive page, the AWS sign-in state and, when signed in through the IceDepot roles, the bucket health results.

#### Scenario: First start
- **WHEN** the user opens the launch URL
- **THEN** the home page shows IceDepot, its version, the pre-alpha status, the never-deletes-local-files statement and a link to the archive page

#### Scenario: Signed in with a healthy bucket
- **WHEN** the person is signed in and the setup stack is deployed
- **THEN** the home page shows who is signed in and every health check

#### Scenario: Not set up yet
- **WHEN** no session is found or the setup stack is missing
- **THEN** the home page links to the setup page
