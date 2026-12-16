# Spec Delta

## MODIFIED Requirements

### Requirement: No outside network calls
The server SHALL make network calls only to AWS endpoints, from the server process, and pages SHALL load no resource from outside the app (no CDN, no web fonts, no analytics). The browser SHALL never call AWS directly and SHALL never receive AWS credentials.

#### Scenario: Offline
- **WHEN** the computer has no internet connection
- **THEN** the home page loads completely, with its styles, and says that AWS cannot be reached

#### Scenario: Only AWS
- **WHEN** IceDepot runs
- **THEN** every outgoing connection goes to an AWS endpoint
