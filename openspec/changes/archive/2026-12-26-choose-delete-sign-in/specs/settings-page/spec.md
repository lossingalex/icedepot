## ADDED Requirements

### Requirement: Signing in to delete
The page SHALL have a part to see and change how long a sign-in can delete (specs/delete-sign-in). The page itself SHALL still open without an answer from AWS: this part SHALL be loaded after it, and without JavaScript the page SHALL link to it.

#### Scenario: No connection
- **WHEN** the user opens the Settings page without an internet connection
- **THEN** the other settings can be used, and this part says that AWS cannot be reached
