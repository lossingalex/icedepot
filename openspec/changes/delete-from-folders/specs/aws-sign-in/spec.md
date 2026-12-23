# aws-sign-in Specification (delta)

## MODIFIED Requirements

### Requirement: Work under way at a sign-out
Before signing out, the page SHALL say which work under way it stops. An upload SHALL be stopped as with **Stop**: it ends the current file, writes its records and gives the archive lock back, and the uploads that wait SHALL wait for the person. The delete of a folder SHALL be stopped after the group of files under way. A sync, an audit and the delete of one file SHALL be waited for. Reading folders on this computer SHALL go on.

#### Scenario: Upload under way
- **WHEN** the person signs out while a folder is uploaded
- **THEN** the upload stops after the current file, the lock is given back, and only then is the sign-in removed

#### Scenario: Delete under way
- **WHEN** the person signs out while an archived file is being deleted
- **THEN** the sign-in is removed after the delete ended and gave the lock back

#### Scenario: Folder that waits
- **WHEN** a second folder waits for its upload
- **THEN** it does not start by itself, neither now nor after the next sign-in

#### Scenario: Delete of a folder under way
- **WHEN** the person signs out while a folder of 1,000 files is deleted
- **THEN** no further group of files is started, the files that are left stay recorded as archived, and the sign-in is removed after the lock was given back
