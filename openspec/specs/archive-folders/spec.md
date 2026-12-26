# archive-folders Specification

## Purpose

Defines the folder of the archive that files are saved in: how its path is typed, what the name of the chosen folder adds to it, what the page suggests and shows, and what the catalog and the bucket hold.

## Requirements

### Requirement: Folder path in the archive
The user SHALL be able to give the folder of the archive as a path of one or more names with `/` between them. Slashes at both ends, doubled slashes and spaces around a name SHALL not count, and `\` SHALL count as `/`. The path SHALL be in Unicode NFC. A name that is `.` or `..`, is longer than 255 bytes in UTF-8, or holds control or invisible formatting characters or line breaks, and a path too long for a key, SHALL be refused with a message that says why.

#### Scenario: Two levels
- **WHEN** the user types `photo/mobile/` or `photo/mobile`
- **THEN** both mean the folder `mobile` in the folder `photo`

#### Scenario: Way out
- **WHEN** the user types `photo/../mobile`
- **THEN** it is refused with a message

### Requirement: The name of the chosen folder
The name of the chosen folder, as given and not the target of a link, SHALL be added at the end of the typed path unless the user says not to. With no path typed, it SHALL be the folder. For files chosen one by one, it SHALL be the name of the folder they are in. With no path typed and no name kept, nothing SHALL be archived and the user SHALL be told to type a folder or keep the name.

#### Scenario: Name kept
- **WHEN** the user types `photo` and archives the folder `2016` of the computer
- **THEN** its file `a.jpg` is stored as `data/photo/2016/a.jpg` and shown in `photo/2016`

#### Scenario: Name not kept
- **WHEN** the user types `photo`, unticks the box and archives the folder `2016`
- **THEN** its file `a.jpg` is stored as `data/photo/a.jpg` and shown in `photo`

#### Scenario: Nothing typed
- **WHEN** the user archives the folder `2016` and changes nothing
- **THEN** its files go to `2016`, at the top of the archive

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

### Requirement: Suggested folders
The field SHALL suggest the folders of the last archived bucket, as the Folders page shows them, empty ones included, and those of the folders under review, whose path contains the typed text, ignoring case. Folders with the text in their own name SHALL come before those only below such a folder; in each group, paths that start with it come first, then those where a name does. At most 8 SHALL be shown, with the number of the others. With nothing typed, the folders at the top SHALL come first.

#### Scenario: Text anywhere in the path
- **WHEN** the archive has `photo`, `photo/phone`, `2026/photo` and `papers`, and the user types `phot`
- **THEN** the field suggests `photo`, `2026/photo` and `photo/phone`, in this order

#### Scenario: Many folders in one
- **WHEN** `photo` has a folder for each of 20 years, there is `2026/photo` too, and the user types `phot`
- **THEN** `photo` and `2026/photo` are the first two

#### Scenario: Many folders
- **WHEN** 20 folders contain the typed text
- **THEN** 8 are shown, and a line says that there are 12 more and to keep typing

#### Scenario: Only what is typed
- **WHEN** the one folder that fits is exactly what is typed
- **THEN** no list opens over the line below

### Requirement: Suggestions stay out of the way
The user SHALL be able to pick a suggestion with the keyboard, the mouse or a finger, or to type a new folder. The suggestions SHALL come from this computer only, without an AWS call, and when the catalog cannot be read the form SHALL still work. What a browser remembers from earlier forms SHALL NOT be mixed in.

#### Scenario: Catalog that cannot be read
- **WHEN** the local catalog cannot be opened
- **THEN** the archive page opens, and a typed folder can be used

### Requirement: Likely mistakes are said
When the archive has the same path with other capital letters, the page SHALL say so and offer that one. When the typed path already ends with the name that is kept, so that it would come twice, the page SHALL say so and offer the path with the name once. Neither SHALL be changed without the user.

#### Scenario: Capital letters
- **WHEN** the archive has `photo` and the user types `Photo`
- **THEN** the page says that `photo` is there and that capital letters count, with a button that takes it

#### Scenario: Name twice
- **WHEN** the folder `2016` is chosen and the user picks `photo/2016`
- **THEN** the page shows `photo/2016/2016` and offers `photo/2016`

### Requirement: A folder archived before goes to the same place
When the user chooses a folder that was archived before, the form SHALL be filled in with the path it went to last, unless something was typed, and SHALL say so. The commands SHALL use that path when no folder is given, and print it. What was filled in SHALL NOT follow when another folder is chosen.

#### Scenario: New files of a folder
- **WHEN** the folder `2016` was archived to `photo/2016` and is chosen again
- **THEN** the form shows `photo` with the box ticked, and the new files go to `photo/2016`

#### Scenario: Another name than the folder's
- **WHEN** the folder `2016` was archived as `Trip`, also by a version before folder paths, and is chosen again
- **THEN** the form shows `Trip` with the box not ticked, and the new files go to `Trip`

### Requirement: Same name in the same folder
A file whose place holds another content already SHALL be stored with a number, and the review SHALL say before the upload how many there are, which ones, and that nothing is replaced. Files that are in the archive at another place SHALL not be uploaded again nor moved, and the review SHALL say that they stay shown where they are and that Move changes that.

#### Scenario: Two phones in one folder
- **WHEN** `photo` holds `IMG_1.jpg` and another `IMG_1.jpg` is archived to `photo` with the box not ticked
- **THEN** the review names it, and it is stored as `data/photo/IMG_1 (2).jpg`

#### Scenario: Archived elsewhere
- **WHEN** the folder `2016` is in the archive and is archived again to `photo/2016`
- **THEN** nothing is uploaded, the review says that its files stay shown in `2016`, and names Move

### Requirement: What is stored
The first name of the path SHALL be recorded as the collection of the object, and the rest with the path in the folder as its relative path, in the catalog, the manifests and the move records, so that a rebuild from the bucket alone, and an IceDepot from before folder paths, give each file the same place.

#### Scenario: Rebuilt
- **WHEN** the catalog is rebuilt from the bucket after `2016` was archived to `photo/mobile`
- **THEN** its files are in `photo/mobile/2016`, and `icedepot report` on the folder still finds them when given `--folder photo/mobile`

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
