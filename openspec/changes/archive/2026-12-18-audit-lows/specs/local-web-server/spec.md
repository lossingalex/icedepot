## MODIFIED Requirements

### Requirement: Launch token
At each start the server SHALL create a new random launch token of at least 128 bits. The launch URL SHALL carry it once; on that first request the server SHALL set it as an HttpOnly, SameSite=Strict, path-wide cookie and redirect to the same page without the token in the URL. Every other request without a valid token cookie SHALL be rejected with status 403.

#### Scenario: Opening the launch URL
- **WHEN** the browser opens the launch URL
- **THEN** the server sets the token cookie and redirects to the home page, whose URL no longer contains the token

#### Scenario: Request without the cookie
- **WHEN** a request arrives without the token cookie, or with a wrong token
- **THEN** the server answers 403 and shows no IceDepot content

#### Scenario: Token from an earlier run
- **WHEN** the browser still has the cookie from a previous run
- **THEN** the server answers 403, because each run has a new token

#### Scenario: Token with other characters
- **WHEN** a launch URL or cookie carries a token with characters outside ASCII
- **THEN** the server answers 403, as for any wrong token

### Requirement: No error details in responses
When a request fails on an error that is not one of IceDepot's own messages for the user, the server SHALL answer with a fixed text that says what failed and that the details are in the terminal window where IceDepot runs, and SHALL write the error to its log there instead. A response SHALL never hold the text or traceback of such an error.

#### Scenario: Preview download fails
- **WHEN** S3 refuses the download of a preview with an error naming a local path
- **THEN** the preview route answers 502 with a fixed text, and the path appears only in the log

#### Scenario: Unexpected error during a page run
- **WHEN** a page run stops on an error IceDepot does not expect
- **THEN** the run page says IceDepot stopped on an unexpected error and where the details are, without the error's text, and the log holds the error with its traceback

#### Scenario: Adding to the restore basket fails
- **WHEN** adding files to the restore basket fails because the restore file cannot be written
- **THEN** the add route answers 503 with a fixed text that points to the terminal window, and the error's text appears only in the log

#### Scenario: Restore basket cannot be changed
- **WHEN** taking files out of the restore basket, or emptying it, fails because the restore file cannot be written
- **THEN** the route answers 503 with a fixed text that points to the terminal window, and the error's text appears only in the log

#### Scenario: Catalog cannot be read on a browse page
- **WHEN** the folder view, timeline, gallery or search endpoint cannot read the catalog
- **THEN** it answers 503 (500 for the search endpoint) with a fixed text that points to the terminal window, and the catalog's path appears only in the log
