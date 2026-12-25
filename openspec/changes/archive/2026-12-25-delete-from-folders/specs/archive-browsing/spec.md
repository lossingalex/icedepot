# archive-browsing Specification (delta)

## ADDED Requirements

### Requirement: Delete from the folders and the library
The page of a folder SHALL have **Delete this folder**, and the bar of ticked files in the folders and the library SHALL have **Delete…**. Both SHALL lead to the plan of the delete (specs/archive-delete), which changes nothing until it is confirmed and has a way back to the page it came from. They SHALL work without JavaScript.

#### Scenario: Delete a folder
- **WHEN** the user presses "Delete this folder" on `trips/Samui`
- **THEN** a page shows what leaves the archive and what stays, and nothing is deleted yet

#### Scenario: Ticked files
- **WHEN** the user ticks 3 files and presses "Delete…"
- **THEN** the page shows these files, and the video of a ticked Live Photo with it

### Requirement: Delete a file from one folder only
When a file has other places, its delete page SHALL first offer to delete it from this folder only, which leads to the plan of a delete by place (specs/archive-delete), and then the delete with every place.

#### Scenario: File with other places
- **WHEN** the user opens the delete page of a file that was also found at `phone/a.jpg`
- **THEN** the page offers "Delete from this folder only" before the delete with every place

## MODIFIED Requirements

### Requirement: Delete from the viewer
The page of a file and the viewer SHALL have a Delete link, next to Share and Move, to `/delete?id=<object id>`, which shows the file's picture, the delete plan and the early-deletion charge with a form. The page SHALL delete only when the form carries the CSRF token and the word `delete` typed in its box, in the viewer as on its own page, and SHALL show fixed texts only, with error details in the server's log. After a delete in the viewer, the grid SHALL be shown again without the file.

#### Scenario: Word not typed
- **WHEN** the form is sent without the word `delete`
- **THEN** the page says nothing was deleted, and nothing is

#### Scenario: Deleted in the viewer
- **WHEN** the user deletes a file in the viewer and closes the message
- **THEN** the grid no longer shows the file
