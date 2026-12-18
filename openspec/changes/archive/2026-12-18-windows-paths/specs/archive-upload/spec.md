# Spec Delta

## ADDED Requirements

### Requirement: Long paths and files in use during an upload
On Windows, the upload SHALL open each file with the long path form when its path is 248 characters or more, and an upload of a file another program holds SHALL fail for that file only, saying it is in use by another program. The catalog SHALL keep the plain path.

#### Scenario: File locked at upload time
- **WHEN** another program holds a planned file open for itself when its upload starts
- **THEN** that file fails with the in-use reason, nothing is stored for it, and the other files go on
