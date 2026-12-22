## MODIFIED Requirements

### Requirement: Archive chosen files from the page
The archive form SHALL take a folder, the path of one file, or a folder with chosen files. With chosen files, the form SHALL list them, let the user untick each one, and link to archiving the whole folder. The plan SHALL then cover only those files; with every file unticked, no plan SHALL be made and the form SHALL ask to tick at least one file or to archive the whole folder. Files that cannot be archived together SHALL show the form again with the reason.

#### Scenario: One file
- **WHEN** the user types the path of a file and asks for the plan
- **THEN** the plan covers only that file, in the collection named after its folder

#### Scenario: Every file unticked
- **WHEN** the user unticks all the chosen files and asks for the plan
- **THEN** no plan is made, and the form lists the files again and says to tick at least one file or archive the whole folder

### Requirement: Folders archived before
The archive page SHALL list up to five folders of the last archived bucket that were archived before, the latest first, each with a link that puts it in the form. It SHALL list only folders that are still on this computer, and SHALL NOT look at a path that can name another computer: a network share, on Windows any path without a drive letter, and on macOS and Linux the folders `/net` and `/Network`. The list SHALL only be shown while no folder is chosen.

#### Scenario: Archive a folder again
- **WHEN** a folder was archived and is still on this computer
- **THEN** the archive page lists it, and its link opens the form with that folder

#### Scenario: Folder of another computer
- **WHEN** the catalog holds a run of a folder that is not on this computer, or on a network share
- **THEN** the page does not list it, and does not contact the share
