## MODIFIED Requirements

### Requirement: To do list
The overview SHALL list what waits for the user, each line leading to its page: restored files to download and until when, files on their way back, files in the basket, folders reviewed on the archive page that wait for an answer, folders archived since IceDepot started, and uploads of folders on this computer that ended early, with the folder but without choosing it in the form (the run may have been for a few of its files). When nothing waits, it SHALL say so.

#### Scenario: Restored files wait
- **WHEN** 4 files of one request can be downloaded until Saturday
- **THEN** the list shows Ready with 4 files and that day, and leads to the page of that request

#### Scenario: Upload under way
- **WHEN** an upload is running
- **THEN** it is not listed as one that ended early

#### Scenario: Upload of chosen files ended early
- **WHEN** a run for three files of `Downloads` ended early
- **THEN** the overview says to archive the same folder or files again, and its link does not offer the whole folder

#### Scenario: Reviewed folders wait
- **WHEN** two folders of the archive page are reviewed and not agreed to yet
- **THEN** the list says that 2 folders wait for an answer, and leads to the archive page

#### Scenario: Archived folder
- **WHEN** a folder was archived and is still on this computer
- **THEN** the list leads to its page, and does not itself call any file safe to delete
