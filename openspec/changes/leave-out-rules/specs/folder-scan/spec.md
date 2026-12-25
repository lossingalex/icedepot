## MODIFIED Requirements

### Requirement: Ignore rules
The scan SHALL skip files whose names match the ignore rules, case-insensitively, comparing the NFC form of names and patterns. The default rules are `.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini`, `~$*`, `.~lock.*#` and `*.tmp`. They SHALL always apply. Ignored files SHALL be counted and listed. The caller MAY give rules of the user on top (specs/leave-out-rules); the files these leave out SHALL be listed apart, each with the reason and its size.

#### Scenario: System files
- **WHEN** the folder holds `.DS_Store`, `._IMG_1.jpg` and `IMG_1.jpg`
- **THEN** only `IMG_1.jpg` is listed as a file to archive, and the other two are listed as ignored

#### Scenario: Extra pattern
- **WHEN** the caller leaves out the name `*.lrcat-wal`
- **THEN** files matching it are not listed as files to archive, and are listed as left out with that reason
