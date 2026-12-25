## ADDED Requirements

### Requirement: Uploads that did not archive everything
The to do list SHALL name a folder whose upload was stopped and a folder with files that could not be archived, each with a way to go on. It SHALL NOT show such a folder as finished, and SHALL NOT say of any folder that it is archived: files can have been deleted from the archive since.

#### Scenario: Stopped upload
- **WHEN** the upload of `Big` was stopped after 4 of 12 files
- **THEN** the list says that the upload of `Big` was stopped and offers to go on, and has no line to clean up `Big`

#### Scenario: Most files failed
- **WHEN** 28 of 30 files could not be archived
- **THEN** the list offers to try again for the 28 files, and has no line to clean up the folder

## MODIFIED Requirements

### Requirement: To do list
The overview SHALL list what waits for the user, each line leading to its page: restored files to download and until when, files on their way back, files in the basket, folders reviewed on the archive page that wait for an answer, folders uploaded since IceDepot started, and uploads of folders on this computer that ended early, with the folder but without choosing it in the form (the run may have been for a few of its files). When nothing waits, it SHALL say so.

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
- **WHEN** the upload of a folder finished with no file left out, and the folder is still on this computer
- **THEN** the list says when it finished and leads to its page, and does not itself call any file safe to delete

### Requirement: Last runs and health lines
The overview SHALL list the last archive runs and restore requests together, the newest first, and the files archived last with their thumbnails. A run SHALL say how many files it could not archive, and that it was stopped when it was. It SHALL give one line each on the bucket checks, the catalog sync and the audit, leading to that part of the health page.

#### Scenario: All is well
- **WHEN** all 6 checks of the bucket pass
- **THEN** the overview says 6 of 6 bucket checks pass, and the checks themselves are on the health page

#### Scenario: Every file failed
- **WHEN** an upload ends with all of its 3 files failed
- **THEN** its line says that nothing was archived and 3 files were not, not that there was nothing new

### Requirement: Reminder of an upload that was cut off
The to do list SHALL keep an upload that ended without its last step, for a folder still on this computer, until the same folder is archived again, also when a sync has finished the records of the run meanwhile.

#### Scenario: First page after a power cut
- **WHEN** the power goes in the middle of an upload, and IceDepot is opened again
- **THEN** the sync finishes the records of the run, and the list still says that the upload ended early

#### Scenario: Archived again
- **WHEN** the person then archives the same folder again
- **THEN** the list no longer names it

#### Scenario: Another folder
- **WHEN** the uploads of two folders were cut off, and the person archives one of them again
- **THEN** the list still names the other one

#### Scenario: Photos import
- **WHEN** an Apple Photos import was cut off, and the person starts an import into the same collection, which exports to a new folder
- **THEN** the list no longer names the earlier one
