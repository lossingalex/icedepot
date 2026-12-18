## ADDED Requirements

### Requirement: A refused status check keeps the record
When S3 refuses a file's status check for another reason than the file not being in the bucket (an expired sign-in, throttling), IceDepot SHALL keep what was recorded for that file, with a note that it was not checked, as it does when S3 cannot be reached. Only "not found" SHALL mark the file failed.

#### Scenario: Check refused
- **WHEN** a basket's files are recorded as ready and the next check is refused because the sign-in ran out
- **THEN** the files stay ready with their expiry time, each with a note that it was not checked

### Requirement: Basket file left by a stopped request
When the open basket is requested and a basket file with its id is already in the bucket (written by a request that stopped before the basket was marked requested on this computer), IceDepot SHALL give the basket a new id and write its basket file under that id, so the basket file always lists the files of the request.

#### Scenario: Request stopped after the basket file
- **WHEN** a request wrote the basket file of the open basket and stopped, then a file is added and the basket is requested again
- **THEN** the basket is requested under a new id whose basket file lists every file of the basket
