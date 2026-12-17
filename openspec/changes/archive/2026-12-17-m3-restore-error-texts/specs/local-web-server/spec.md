## MODIFIED Requirements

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
