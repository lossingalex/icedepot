## ADDED Requirements

### Requirement: Two folders at work share the free space
A folder may be read while another is uploaded. The free space check of one SHALL leave out what the other still has to download to the same disk. When that is why there is no room, the page SHALL say so, and to try again when the other folder is done.

#### Scenario: Room for one
- **WHEN** an upload still has to download 2 GB, the disk has 2.5 GB free, and a folder with online-only files is reviewed
- **THEN** no file of that folder is read, and the page says that another folder at work still needs 2 GB
