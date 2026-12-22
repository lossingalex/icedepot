## MODIFIED Requirements

### Requirement: Audit page
The local web interface SHALL have the audit on the health page (`/health#audit`; `/audit` leads there), with a button and a box for the object check. The button SHALL need the page's CSRF token and SHALL run the audit in the background as the server's one run, never at the same time as an archive run or a catalog sync.

#### Scenario: Run from the page
- **WHEN** a signed-in user presses the audit button on `/health`
- **THEN** the audit runs once and the page shows its result

#### Scenario: Busy server
- **WHEN** an archive run is under way and the user presses the audit button
- **THEN** the audit does not start and the page says another run is under way

### Requirement: Audit page result
The health page SHALL show that the audit is running, then the last result of this server run: the counts, the problems and the notes grouped by kind, or why the audit could not run. When the user is not signed in, the page SHALL say so and offer no audit button.

#### Scenario: Signed out
- **WHEN** the user is not signed in and opens `/health`
- **THEN** the page says so and shows no audit button

### Requirement: Audit page errors are fixed texts
When the audit cannot run, the health page SHALL show a fixed text that says whether the bucket or the catalog could not be read. The error's own text SHALL only go to the server's log.

#### Scenario: S3 refuses
- **WHEN** S3 refuses the listing with a message that names the role
- **THEN** the page says the bucket could not be read, without the role's name, and the log has the message

