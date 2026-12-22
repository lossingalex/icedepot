## MODIFIED Requirements

### Requirement: Folder browser
The app SHALL offer its own folder browser at `/archive/browse` that lists the folders and the files inside a folder, starting at the user's home folder, with a link to the parent folder and a button that puts the shown folder in the archive form. Listing SHALL only read names. A path that is not a readable folder SHALL show a message instead of a listing.

#### Scenario: Browse to a folder
- **WHEN** the user opens the folder browser and follows a subfolder link
- **THEN** the page lists that subfolder's own folders and offers to choose it

#### Scenario: Not a folder
- **WHEN** the browser is asked for a path that does not exist
- **THEN** the page says the folder cannot be opened and lists nothing

## ADDED Requirements

### Requirement: Tick files in the folder browser
Each file in the folder browser SHALL have a box to tick, and a button SHALL put the ticked files in the archive form. At most 500 files SHALL be shown, with the number left out.

#### Scenario: Tick files
- **WHEN** the user ticks two files and presses the button
- **THEN** the archive form shows the folder and the two files

### Requirement: Archive chosen files from the page
The archive form SHALL take a folder, the path of one file, or a folder with chosen files. With chosen files, the form SHALL list them, let the user untick each one, and link to archiving the whole folder. The plan SHALL then cover only those files. Files that cannot be archived together SHALL show the form again with the reason.

#### Scenario: One file
- **WHEN** the user types the path of a file and asks for the plan
- **THEN** the plan covers only that file, in the collection named after its folder

### Requirement: Native file dialog
On macOS and Windows the archive page SHALL offer a button that opens the system's file dialog, where several files can be chosen, with no shell. The chosen files SHALL be put in the form. Cancelling SHALL leave the form empty. Elsewhere the button SHALL not be shown and its route SHALL answer 404.

#### Scenario: Files chosen in Finder
- **WHEN** the user on macOS presses the button and chooses two files of a folder
- **THEN** the archive form shows the folder and the two files

#### Scenario: Too many files
- **WHEN** the chosen files do not fit in a page address
- **THEN** the page says to choose fewer files or archive the whole folder
