## MODIFIED Requirements

### Requirement: Safe-to-delete report on the page
After an upload the page SHALL show the safe-to-delete report built by the same core function as `icedepot report` (whole folder, safe folders, loose files, files to keep with the reason), and a link that downloads the "where did my files go" note as a text file.

#### Scenario: Archive finished
- **WHEN** every file of the folder is archived and verified
- **THEN** the page says the whole folder is safe to delete and offers the note download

#### Scenario: Note download
- **WHEN** the user follows the note link
- **THEN** the browser receives the note as a plain-text attachment, and IceDepot writes no file

## ADDED Requirements

### Requirement: Safe to delete is checked again
The report SHALL be made again, from the folder and the catalog as they are, each time the page or the note is opened, and the page SHALL say when the files were checked. What the run read of a file SHALL count as long as its size and modified time are the same. When that cannot be done, or the folder is gone, nothing SHALL be called safe.

#### Scenario: A file changed after the upload
- **WHEN** a file of the folder is changed, or a new one added, and the page is opened again
- **THEN** that file is listed as one to keep, and the folder is not called safe to delete

#### Scenario: Deleted from the archive
- **WHEN** an archived copy is deleted from the archive and the page is opened again
- **THEN** the file on this computer is listed as not archived, and is not in the note

#### Scenario: An edit that kept its date
- **WHEN** a file was edited in place with its size and date kept, the review found the change, and its upload failed or was stopped
- **THEN** the page and the note do not call that file safe

#### Scenario: Folder that cannot be read
- **WHEN** the folder is on a network share that went away, or its permission was taken back
- **THEN** the page opens and says that IceDepot could not check it now

#### Scenario: Folder gone
- **WHEN** the user deleted the folder and opens the page again
- **THEN** the page says that the folder is not on this computer any more, and leads to its files in the library
