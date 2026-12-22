## ADDED Requirements

### Requirement: Page of a file
`GET /file?id=<object id>` SHALL show one verified file of the archive: its largest stored still, or its clip to play, the state of its restore in words, its capture date, camera, place, size, dimensions, length, folder, other paths and archive date as far as they are recorded. It SHALL offer to add the file to the restore basket, or lead to its restore, and SHALL link to sharing and deleting it. Any other id SHALL get a 404 with a message.

#### Scenario: A photo
- **WHEN** the user opens the page of an archived photo
- **THEN** the page shows its preview, when it was taken, its size, its folder and "Archived"

#### Scenario: Restored copy ready
- **WHEN** the file's restored copy is ready
- **THEN** the page says until when, and leads to the download instead of the basket

#### Scenario: Not verified
- **WHEN** the id is of a missing file, a file of another bucket, or nothing
- **THEN** the server answers 404

### Requirement: Viewer
With JavaScript on, choosing a tile SHALL open the file full screen over the grid: a photo in its largest stored still, a video playing its longest stored clip (`clip480`, else `clip480-5s`) when one is stored, else its poster, and the icon of its type when it has neither. Beside it the viewer SHALL show what the page of the file shows, and below it the other files of the grid page.

#### Scenario: Video with clip
- **WHEN** the user opens a video tile whose 10-second clip is stored
- **THEN** the viewer plays `/previews/<SHA-256>/clip480`

#### Scenario: Video with a 5-second clip
- **WHEN** the user opens a video tile whose only clip is the 5-second one
- **THEN** the viewer plays `/previews/<SHA-256>/clip480-5s`

#### Scenario: Next file
- **WHEN** the user presses the right arrow key
- **THEN** the next file of the page is shown with its own facts, and no button of the file before is left

#### Scenario: JavaScript off
- **WHEN** the browser has JavaScript disabled
- **THEN** choosing a tile opens the page of the file

### Requirement: Moving in the viewer
The viewer SHALL have previous, next and close buttons, and SHALL answer the left and right arrow keys, Escape and a swipe. Its script SHALL come from the app's own `static/` folder.

#### Scenario: Arrow keys
- **WHEN** the user presses the left arrow key on the third file, then Escape
- **THEN** the second file is shown, then the grid with that file in focus

### Requirement: Restore basket from the viewer
Adding the file to the restore basket from the viewer SHALL keep the viewer open and say that the file is in the basket. A file already in the open basket SHALL say so instead of offering to add it.

#### Scenario: Added
- **WHEN** the user presses "Add to restore basket" in the viewer
- **THEN** the file is in the basket and the viewer still shows it

### Requirement: Delete from the viewer
The page of a file and the viewer SHALL have a Delete link, under "More", to `/delete?id=<object id>`, which shows the file's picture, the delete plan and the early-deletion charge with a form. The page SHALL delete only when the form carries the CSRF token and the word `delete` typed in its box, in the viewer as on its own page, and SHALL show fixed texts only, with error details in the server's log. After a delete in the viewer, the grid SHALL be shown again without the file.

#### Scenario: Word not typed
- **WHEN** the form is sent without the word `delete`
- **THEN** the page says nothing was deleted, and nothing is

#### Scenario: Deleted in the viewer
- **WHEN** the user deletes a file in the viewer and closes the message
- **THEN** the grid no longer shows the file

### Requirement: Live Photo in the grid and the viewer
The folder view and the library SHALL leave a Live Photo's video out of the grid and show its photo with a "Live" mark. The viewer and the page of the file SHALL show the photo's still with the video's longest stored clip ready to play from it.

#### Scenario: Viewer
- **WHEN** the user opens a Live Photo tile whose video has a stored clip
- **THEN** the viewer shows the still with the clip `/previews/<SHA-256 of the video>/<clip variant>` ready to play

## REMOVED Requirements

### Requirement: Lightbox
**Reason**: The viewer replaces it.
**Migration**: See the requirement "Viewer".

### Requirement: Delete from the lightbox
**Reason**: The viewer replaces it.
**Migration**: See the requirement "Delete from the viewer".

### Requirement: Live Photo in the grid and lightbox
**Reason**: The viewer replaces the lightbox.
**Migration**: See the requirement "Live Photo in the grid and the viewer".

## MODIFIED Requirements

### Requirement: Browse from the catalog only
The library, the folder view, the page of a file and the viewer SHALL read only the local catalog, the local restore records and the preview route. They SHALL show the verified objects of the bucket of the catalog's latest batch, SHALL never request a restore, never read under `data/`, and never write anything, except the restore basket when the user adds files to it.

#### Scenario: Empty catalog
- **WHEN** nothing is archived yet
- **THEN** the folder view and the library say that nothing is archived yet and link to the archive page

#### Scenario: Not verified
- **WHEN** an object is still uploading or missing
- **THEN** it is not listed

### Requirement: Thumbnail grid
Each file in a grid SHALL show its grid thumbnail from `/previews/<SHA-256>/s256` when the catalog records one, otherwise the icon of its type, with its name as the text alternative. Each tile SHALL link to the page of the file, which shows its largest stored still: the photo preview `p1600`, else `p1024`, else `p512`, else the poster, else the thumbnail. A grid SHALL show at most 200 files per page with links to the previous and next pages.

#### Scenario: Photo without preview
- **WHEN** a photo has a grid thumbnail and no photo preview
- **THEN** its page and the viewer show `/previews/<SHA-256>/s256`

#### Scenario: Photos with different preview sizes
- **WHEN** a folder holds a photo with `p1600` and a photo with `p512`
- **THEN** the viewer shows `/previews/<SHA-256>/p1600` for one and `/previews/<SHA-256>/p512` for the other

#### Scenario: Many files
- **WHEN** a folder holds 250 files
- **THEN** the first page shows 200 and links to a second page with 50
