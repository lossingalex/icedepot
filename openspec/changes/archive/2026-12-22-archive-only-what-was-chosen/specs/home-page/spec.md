## MODIFIED Requirements

### Requirement: To do list
The overview SHALL list what waits for the user, each line leading to its page: restored files to download and until when, files on their way back, files in the basket, files the last run found safe to delete, and uploads of folders on this computer that ended early, with the folder and without choosing it in the form, since the run may have been for a few of its files. When nothing waits, it SHALL say so.

#### Scenario: Restored files wait
- **WHEN** 4 files of one request can be downloaded until Saturday
- **THEN** the list shows Ready with 4 files and that day, and leads to the page of that request

#### Scenario: Upload under way
- **WHEN** an upload is running
- **THEN** it is not listed as one that ended early

#### Scenario: Upload of chosen files ended early
- **WHEN** a run for three files of `Downloads` ended early
- **THEN** the overview says to archive the same folder or files again, and its link does not offer the whole folder
