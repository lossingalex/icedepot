## MODIFIED Requirements

### Requirement: Folders archived before
The archive page SHALL list up to five folders of the last archived bucket that were archived before, the latest first, each with a link that puts it in the form. It SHALL list only folders that are still on this computer, and SHALL NOT look at a path that can name another computer: a network share, on Windows any path without a drive letter, and on macOS and Linux the folders `/net` and `/Network`, also when a link leads there. The list SHALL only be shown while no folder is chosen.

#### Scenario: Archive a folder again
- **WHEN** a folder was archived and is still on this computer
- **THEN** the archive page lists it, and its link opens the form with that folder

#### Scenario: Folder of another computer
- **WHEN** the catalog holds a run of a folder that is not on this computer, or on a network share
- **THEN** the page does not list it, and does not contact the share

#### Scenario: Link to a network folder
- **WHEN** the catalog names `/Volumes/Macintosh HD/net/server/share` and `/Volumes/Macintosh HD` is a link to `/`
- **THEN** the folder is not listed, and nothing under `/net` is looked at
