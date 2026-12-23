# integrity-audit Specification (delta)

## ADDED Requirements

### Requirement: Deleted from the archive is no problem
The audit SHALL read the deletion records under `_deletions/`. It SHALL leave out what a manifest says of a file that was deleted before its key was used again, and of a path that was taken out of the records after the manifest was written, by the times S3 received them. A deletion record that cannot be read SHALL be a problem.

#### Scenario: Folder deleted and archived again
- **WHEN** a folder was deleted and archived again, with one of its files edited since
- **THEN** the audit reports no problem

#### Scenario: Place taken out
- **WHEN** a folder was deleted and one of its files stayed in the archive at another place
- **THEN** the audit reports no problem
