## ADDED Requirements

### Requirement: Add files to the restore basket from the browse pages
The gallery, folder and timeline pages SHALL show a tick box on each file of a grid and a button that adds the files ticked to the restore basket. The gallery SHALL also offer to add every file its search finds, the folder page every file of the folder and its subfolders, and the timeline every file of the month shown. These buttons SHALL send forms with the CSRF token and SHALL bring the user back to the same page with the number of files added. Pages SHALL link to the Restore page.

#### Scenario: Two files ticked
- **WHEN** the user ticks two files on the gallery and adds them
- **THEN** the basket holds those two files and the gallery shows "2 files added to the restore basket"

#### Scenario: Whole month
- **WHEN** the user adds every file of March 2019 from the timeline
- **THEN** the basket holds every verified file of that month
