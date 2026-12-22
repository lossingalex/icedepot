## ADDED Requirements

### Requirement: Scan of chosen files
IceDepot SHALL be able to scan chosen files that share one folder. Only those files SHALL be listed, by the same rules as in a scan of their folder, with their name as the path in the folder. Files of different folders, a mix of folders and files, and a path that is not a file SHALL be refused. A chosen file that is gone when the scan runs SHALL be listed as one that could not be read.

#### Scenario: Two of three files
- **WHEN** a folder holds `a.jpg`, `b.jpg` and `c.jpg` and the user chooses `a.jpg` and `c.jpg`
- **THEN** the scan lists only `a.jpg` and `c.jpg`

#### Scenario: Files in different folders
- **WHEN** the user chooses `2019/a.jpg` and `2020/b.jpg`
- **THEN** IceDepot refuses and says to archive one folder at a time
