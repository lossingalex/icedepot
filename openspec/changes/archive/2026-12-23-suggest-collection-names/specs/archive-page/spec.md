## ADDED Requirements

### Requirement: Collection name in sight
The part of the archive form with the collection name and the preview choices SHALL be open when the page opens.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive`
- **THEN** the collection name field is shown without a click

### Requirement: Suggested collection names
The collection name field SHALL suggest, sorted by name, the collections of the last archived bucket, whether the user typed their name or it came from the folder, and the collections of the folders under review. The user SHALL be able to pick one or to type a new name. Names that cannot be a collection name SHALL be left out. The names SHALL come from this computer only, without an AWS call, and when the catalog cannot be read the form SHALL still open.

#### Scenario: Reuse a collection
- **WHEN** the folder `2019` was archived with no name typed, another one was archived as `Family`, and the user opens the archive page
- **THEN** the field suggests `2019` and `Family`, and a folder archived with `Family` picked goes to that collection

#### Scenario: New collection
- **WHEN** the user types a name that is not in the list
- **THEN** the files go to a new collection of that name

#### Scenario: Folder still under review
- **WHEN** a folder under review is to go to the collection `Trips`, and nothing was uploaded yet
- **THEN** the field suggests `Trips` for the next folder

#### Scenario: Catalog that cannot be read
- **WHEN** the local catalog cannot be opened
- **THEN** the archive page opens, without the names of the archive

### Requirement: Only real collections are suggested
The names a browser remembers from earlier forms SHALL NOT be mixed with the suggested collections.

#### Scenario: A misspelled name
- **WHEN** the user once sent the form with `Famly`, removed the folder from the list, and types `Fam` again
- **THEN** the field suggests `Family` and not `Famly`

### Requirement: The form is kept while a folder is chosen
Choosing a folder or files with the system's dialogs, by dropping them, or in the folder browser SHALL keep the collection name and the preview choices already in the form, also when the choice is refused. Cancelling a dialog SHALL leave the page as it is.

#### Scenario: Name first, folder next
- **WHEN** the user types the collection name `Trips`, then chooses a folder in the Finder
- **THEN** the form shows that folder and `Trips`

#### Scenario: Dialog cancelled after typing
- **WHEN** the user types a name, opens the folder dialog and cancels it
- **THEN** the name is still in the form

### Requirement: Collection names are checked in the form
A typed name that cannot be a collection name SHALL show the form again with the rules for a name, and the folder SHALL NOT be added to the list.

#### Scenario: Name with a slash
- **WHEN** the user types `2019/summer` as the collection name
- **THEN** the form says that the name cannot be used and why, and nothing is read

### Requirement: A folder archived before keeps its collection
The link of a folder archived before SHALL also fill in the collection that folder went to last. That name SHALL NOT follow when another folder is dropped on the page.

#### Scenario: New files of a named folder
- **WHEN** the folder `phone` was archived as `Family`, and the user follows its link under "Archived before"
- **THEN** the form shows the folder and `Family`, and its new files go to `Family`

#### Scenario: Another folder dropped after all
- **WHEN** the user follows the link of `phone`, which fills in `Family`, and then drops the folder `Alps` on the page
- **THEN** the form shows `Alps` with no collection name

### Requirement: The folder's own name is no other choice
A typed or picked name that is the folder's own name SHALL count as no name, so the folder is not listed or read a second time.

#### Scenario: Archived before, still in the list
- **WHEN** the folder `2019` was archived with no name typed and is still in the list, and the user takes it from "Archived before"
- **THEN** the list shows `2019` once

## MODIFIED Requirements

### Requirement: Native file dialog
On macOS and Windows the archive page SHALL offer a button that opens the system's file dialog, where several files can be chosen, with no shell. The chosen files SHALL be put in the form. Cancelling SHALL leave the page as it is. Elsewhere the button SHALL not be shown and its route SHALL answer 404.

#### Scenario: Files chosen in Finder
- **WHEN** the user on macOS presses the button and chooses two files of a folder
- **THEN** the archive form shows the folder and the two files

#### Scenario: Too many files
- **WHEN** the chosen files do not fit in a page address
- **THEN** the page says to choose fewer files or archive the whole folder
