## ADDED Requirements

### Requirement: Folder of the archive in sight
The field for the folder of the archive, the box that keeps the name of the chosen folder, and the line that shows where the files will be SHALL be in sight when the page opens.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive`
- **THEN** the field, the box and the line are shown without a click

### Requirement: A folder path is checked in the form
A path that cannot be a folder of the archive SHALL show the form again with the reason, and the folder SHALL NOT be added to the list.

#### Scenario: Two dots
- **WHEN** the user types `2019/../summer` as the folder of the archive
- **THEN** the form says why it cannot be used, and nothing is read

## MODIFIED Requirements

### Requirement: Archive page
The local web app SHALL serve an archive page at `/archive` with a form that takes a folder of the computer and a folder of the archive (specs/archive-folders). The page SHALL state that IceDepot never deletes files on the computer. Above the form it SHALL show the folders under review (specs/archive-reviews), when there are any.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive` with an empty list
- **THEN** the page shows the folder form and the never-deletes-local-files statement

#### Scenario: Run under way
- **WHEN** the user opens `/archive` while a plan or an upload runs
- **THEN** the page shows the list with that folder, and the form to add another one

### Requirement: Archive chosen files from the page
The archive form SHALL take a folder, the path of one file, or a folder with chosen files. With chosen files, the form SHALL list them, let the user untick each one, and link to archiving the whole folder. The plan SHALL then cover only those files; with every file unticked, no plan SHALL be made and the form SHALL ask to tick at least one file or to archive the whole folder. Files that cannot be archived together SHALL show the form again with the reason.

#### Scenario: One file
- **WHEN** the user types the path of a file and asks for the plan
- **THEN** the plan covers only that file, in the folder of the archive named after its folder

#### Scenario: Every file unticked
- **WHEN** the user unticks all the chosen files and asks for the plan
- **THEN** no plan is made, and the form lists the files again and says to tick at least one file or archive the whole folder

### Requirement: The form is kept while a folder is chosen
Choosing a folder or files with the system's dialogs, by dropping them, or in the folder browser SHALL keep the folder of the archive, the box that keeps the name, and the preview choices already in the form, also when the choice is refused. Cancelling a dialog SHALL leave the page as it is.

#### Scenario: Name first, folder next
- **WHEN** the user types `Trips` as the folder of the archive, then chooses a folder in the Finder
- **THEN** the form shows that folder and `Trips`

#### Scenario: Dialog cancelled after typing
- **WHEN** the user types a folder of the archive, opens the folder dialog and cancels it
- **THEN** it is still in the form

## REMOVED Requirements

### Requirement: Collection name in sight
**Reason**: The archive takes a folder path instead of a collection name (specs/archive-folders).
**Migration**: See "Folder of the archive in sight". The preview choices have their own requirement.

### Requirement: Suggested collection names
**Reason**: The archive takes a folder path instead of a collection name (specs/archive-folders).
**Migration**: See "Suggested folders" in specs/archive-folders.

### Requirement: Only real collections are suggested
**Reason**: The archive takes a folder path instead of a collection name (specs/archive-folders).
**Migration**: See "Suggested folders" in specs/archive-folders.

### Requirement: Collection names are checked in the form
**Reason**: The archive takes a folder path instead of a collection name (specs/archive-folders).
**Migration**: See "A folder path is checked in the form". A name with `/` is now a path.

### Requirement: A folder archived before keeps its collection
**Reason**: The archive takes a folder path instead of a collection name (specs/archive-folders).
**Migration**: See "A folder archived before goes to the same place" in specs/archive-folders.
