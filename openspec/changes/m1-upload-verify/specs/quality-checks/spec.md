# Spec Delta

## ADDED Requirements

### Requirement: No code path overwrites archived objects
A test SHALL fail if the source code writes an S3 object (`put_object`, `complete_multipart_upload` or `copy_object`) without the condition `IfNoneMatch="*"`, so S3 refuses to overwrite an existing object. Calls to writes that cannot carry that condition here (`upload_file`, `upload_fileobj`, `copy`, and the resource API's `put`) SHALL also fail the test. Every exception SHALL be named in the test.

#### Scenario: An unconditional write is added
- **WHEN** code under `src/icedepot` calls `put_object` without `IfNoneMatch="*"`
- **THEN** the test fails and names the file and line
