## ADDED Requirements

### Requirement: Only the bucket root files are replaced
The only exception to the "no overwrites" test SHALL be `core/bucket_files.py`, which may replace `README.txt` and `icedepot.json` with `IfMatch` on the version it read, and SHALL refuse every other key. The test SHALL still fail for a `put_object` with neither `IfNoneMatch="*"` nor `IfMatch` in that file, and for `IfMatch` in any other file.

#### Scenario: Replacing another key
- **WHEN** `core/bucket_files.py` is asked to replace `data/photos/a.jpg`
- **THEN** it refuses and writes nothing

#### Scenario: IfMatch elsewhere
- **WHEN** code outside `core/bucket_files.py` calls `put_object` with `IfMatch` instead of `IfNoneMatch="*"`
- **THEN** the test fails and names the file and line
