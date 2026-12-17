## ADDED Requirements

### Requirement: Ready markers for the restore email
After a request, IceDepot SHALL write the email function's marker `_restores/<basket-id>/ready/<SHA-256 hex of the key>` (empty, S3 Standard, only if absent) for each file S3 answered as already restored or not in an archive storage class, because S3 sends no restore event for those files. A refused marker SHALL not stop the request: it is logged, and the command line says that the basket may get no email.

#### Scenario: Already restored file marked
- **WHEN** one file of a two-file basket already has a restored copy when the basket is requested
- **THEN** that file's marker is written, the other file gets none, and nothing under `data/` changes

#### Scenario: Marker refused
- **WHEN** S3 refuses the marker of a file already restored
- **THEN** the request still records every file, and `icedepot restore request` says the basket may get no email
