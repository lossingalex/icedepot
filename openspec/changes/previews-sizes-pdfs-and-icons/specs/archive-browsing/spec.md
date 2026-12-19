## ADDED Requirements

### Requirement: File type icons
A file with no thumbnail SHALL show an icon of its type, by its extension: photo, video, PDF, document, spreadsheet, presentation, text, audio or compressed archive, and a separate icon for every other type. The icons SHALL be SVG files of IceDepot's own, served from the app's `static/` folder, with no script and no outside link.

#### Scenario: Spreadsheet
- **WHEN** a folder holds `budget.xlsx`
- **THEN** its tile shows `/static/icons/spreadsheet.svg` and its name

#### Scenario: Unknown type
- **WHEN** a folder holds `thing.xyz`
- **THEN** its tile shows `/static/icons/unknown.svg` and its name

## MODIFIED Requirements

### Requirement: Thumbnail grid
Each file in a grid SHALL show its grid thumbnail from `/previews/<SHA-256>/s256` when the catalog records one, otherwise the icon of its type, with its name as the text alternative. Each tile SHALL link to the file's largest stored still: the photo preview `p1600`, else `p1024`, else `p512`, else the poster, else the thumbnail. A grid SHALL show at most 200 files per page with links to the previous and next pages.

#### Scenario: Photo without preview
- **WHEN** a photo has a grid thumbnail and no photo preview
- **THEN** its tile links to `/previews/<SHA-256>/s256`

#### Scenario: Photos with different preview sizes
- **WHEN** a folder holds a photo with `p1600` and a photo with `p512`
- **THEN** their tiles link to `/previews/<SHA-256>/p1600` and `/previews/<SHA-256>/p512`

#### Scenario: Many files
- **WHEN** a folder holds 250 files
- **THEN** the first page shows 200 and links to a second page with 50

### Requirement: Lightbox
With JavaScript on, choosing a tile SHALL open the file in a dialog over the grid: a photo in its largest stored still, a video playing its longest stored clip (`clip480`, else `clip480-5s`) when one is stored, else its poster. The dialog SHALL have previous, next and close buttons, and SHALL answer the left and right arrow keys and Escape. The script SHALL be served from the app's own `static/` folder with no inline script, and the grid SHALL work without it.

#### Scenario: Video with clip
- **WHEN** the user opens a video tile whose 10-second clip is stored
- **THEN** the dialog plays `/previews/<SHA-256>/clip480`

#### Scenario: Video with a 5-second clip
- **WHEN** the user opens a video tile whose only clip is the 5-second one
- **THEN** the dialog plays `/previews/<SHA-256>/clip480-5s`

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** choosing a tile opens the preview itself

### Requirement: Live Photo in the grid and lightbox
The folder view, the timeline and the gallery SHALL leave a Live Photo's video out of the grid and show its photo with a "Live" mark. With JavaScript on, the lightbox SHALL show the photo's still with the video's longest stored clip ready to play from it.

#### Scenario: Lightbox
- **WHEN** the user opens a Live Photo tile whose video has a stored clip
- **THEN** the dialog shows the still with the clip `/previews/<SHA-256 of the video>/<clip variant>` ready to play
