## ADDED Requirements

### Requirement: The delete page deletes only what it showed
The forms of the delete page SHALL carry the key, SHA-256 and size of the file shown, never its catalog id alone, and a value that identifies every file of the plan shown. `POST /delete` SHALL plan again from the key and SHALL delete nothing unless the file still has that content and the plan holds exactly the files shown. Otherwise the page SHALL say that the archive changed since it was shown and that nothing was deleted.

#### Scenario: Sync while the page is open
- **WHEN** the delete page shows `a.jpg`, a sync then gives its catalog id to `b.jpg`, and the person confirms
- **THEN** `b.jpg` keeps every version, and `a.jpg` is deleted only if it is still recorded with the content shown

#### Scenario: Video the page did not show
- **WHEN** a sync brings in the video of the photo shown, and the person confirms
- **THEN** nothing is deleted, and the page now shows both files with a new form
