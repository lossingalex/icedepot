## ADDED Requirements

### Requirement: Audit page errors are fixed texts
When the audit cannot run, the audit page SHALL show a fixed text that says whether the bucket or the catalog could not be read. The error's own text SHALL only go to the server's log.

#### Scenario: S3 refuses
- **WHEN** S3 refuses the listing with a message that names the role
- **THEN** the page says the bucket could not be read, without the role's name, and the log has the message
