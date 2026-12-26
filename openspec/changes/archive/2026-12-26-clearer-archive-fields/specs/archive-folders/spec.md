## MODIFIED Requirements

### Requirement: The path is shown before
Below the field, the page SHALL show the path the files will be saved in as the user types, ticks the box or chooses a folder, and SHALL say whether it is a new folder or one that is there, with its number of files. It SHALL say that the files will be saved there, not that they are. The review SHALL show the path too, before anything is uploaded. Without JavaScript, the page SHALL say that this line does not follow what is changed on the page.

#### Scenario: Tick and untick
- **WHEN** the folder `2016` is chosen, the user types `photo`, then unticks the box
- **THEN** the line shows `photo / 2016`, then `photo`

#### Scenario: New folder
- **WHEN** the user types `photo/mobile`, which the archive does not have
- **THEN** the line says that it is a new folder

#### Scenario: No JavaScript
- **WHEN** the form is opened in a browser without JavaScript
- **THEN** the form can be used, and the page says that the review shows the folder

## ADDED Requirements

### Requirement: The two folders are told apart
On the archive page, the name of the field for the folder of the computer SHALL say that it is on the computer, and that of the field for the folder of the archive that it is an IceDepot folder.

#### Scenario: A folder is chosen
- **WHEN** the user chose a folder and looks at the form
- **THEN** the fields are called "On your computer: folder or file to archive" and "Save it in this IceDepot folder"

### Requirement: The shown path is the one used
Where a page says that files will be saved in a folder, they SHALL be saved there, also after a cancelled folder dialog, after the Back button, and once IceDepot answers again. The review SHALL say that files will be saved in a folder only when it has files to upload.

#### Scenario: Dialog cancelled
- **WHEN** the user types the path of a folder archived before, so that its place is filled in, then opens the folder dialog and cancels it
- **THEN** the field and the box are as before, and the files go to the path the line shows

#### Scenario: Back button
- **WHEN** the user unticks the box, opens another page and comes back with the Back button of the browser
- **THEN** the line shows the path that the field and the box make then

#### Scenario: Nothing to upload
- **WHEN** every file of the chosen folder is in the archive already
- **THEN** the review names the folder, and does not say that files will be saved there

### Requirement: The typed folder and the added name read as one path
The box that keeps the name of the chosen folder SHALL stand after the field, with a slash between them, and SHALL show that name. While the box is not ticked, the name SHALL be crossed out, also without JavaScript. The name SHALL be shown in full: when it does not fit next to the field, it SHALL go below it. For a screen reader the box SHALL say what it does, not only the name.

#### Scenario: Name left out
- **WHEN** the folder `2016` is chosen and the user unticks the box
- **THEN** `2016` is crossed out next to the field

#### Scenario: Narrow screen
- **WHEN** the form is opened on a phone, or the name is very long
- **THEN** the slash and the whole name are shown below the field, and the page does not scroll sideways

#### Scenario: Screen reader
- **WHEN** a screen reader comes to the box of the folder `2016`
- **THEN** it says "Put it in its own subfolder" and `2016`, and whether it is ticked
