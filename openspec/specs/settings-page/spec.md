# settings-page Specification

## Purpose

Defines the Settings page: what this computer keeps to itself and the user can change, for now the room the saved previews may take.

## Requirements

### Requirement: Settings page
The page `/settings` SHALL show how much room the saved previews take on this computer, their limit and their folder, and SHALL say that the oldest ones go first, that they are downloaded again when needed, and that files and the archive are not touched. It SHALL need no answer from AWS.

#### Scenario: Look at the settings
- **WHEN** the user opens the Settings page without an internet connection
- **THEN** it shows, for example, "1.2 GB of 5 GB used"

### Requirement: Choose the limit
The page SHALL let the user choose the limit in whole GB, from 1 to 1,000. Saving SHALL keep it for the next runs, leave the other settings as they are, and start making room at once when the saved previews take more. When that takes more than a few seconds, the page SHALL answer and say that it goes on. A value outside the range SHALL be refused with the range, and nothing SHALL change. When the settings file cannot be read or written, the page SHALL say so.

#### Scenario: A smaller limit
- **WHEN** the saved previews take 4 GB and the user saves a limit of 2 GB
- **THEN** the oldest copies are removed and the page shows at most 2 GB used

#### Scenario: Very many pictures to remove
- **WHEN** a much smaller limit is saved and removing the copies takes a minute
- **THEN** the page answers after a few seconds, says that older pictures are still being removed, and the program can be stopped meanwhile

#### Scenario: Not a possible limit
- **WHEN** the user sends 0 or a text as the limit
- **THEN** the page says to choose from 1 to 1,000 GB, and the limit is unchanged
