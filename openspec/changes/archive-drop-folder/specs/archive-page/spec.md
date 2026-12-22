## ADDED Requirements

### Requirement: Drop a folder on the page
On macOS the Choose step SHALL take a folder, or files of one folder, dropped anywhere on the page, and put it in the form with its full path, as the native dialogs do. Without JavaScript the page SHALL not mention dropping. On other systems the page SHALL not offer it and its route SHALL answer 404.

#### Scenario: Folder dropped from the Finder
- **WHEN** the user on macOS drops the folder `2019` on the page
- **THEN** the archive form shows the full path of that folder, and nothing is read or uploaded yet

#### Scenario: Files dropped
- **WHEN** the user drops two files of one folder
- **THEN** the archive form shows their folder and the two files

#### Scenario: Linux
- **WHEN** the user opens the archive page on Linux
- **THEN** the page does not offer to drop a folder

### Requirement: Only a certain match is dropped
The path of a dropped item SHALL come from the system's record of the last drag. It SHALL be used only when the browser and the system name the same items, each dropped file has the size and modified time the browser saw, and each dropped folder holds the names the browser saw in it and no other; otherwise nothing SHALL be chosen, and the page SHALL say so and offer the other ways to choose. A Finder alias SHALL be refused.

#### Scenario: Another folder of the same name
- **WHEN** the system's last drag is a folder of the same name that does not hold what the browser saw
- **THEN** nothing is chosen, and the page asks to choose the folder with the buttons or to type its path

#### Scenario: Another photo of the same name
- **WHEN** the system's last drag is another `IMG_0001.jpg`, of another size or date
- **THEN** nothing is chosen, and the page asks to choose the file another way

#### Scenario: Finder alias
- **WHEN** the user drops a Finder alias of a folder
- **THEN** nothing is chosen, and the page says to drop the original

### Requirement: What a drop compares
Links and hidden files, which browsers may leave out, SHALL NOT count, and for a folder with more than 2,000 names only the first ones the browser sent SHALL be compared. Matching SHALL read names, sizes and times, and at most the first bytes of a dropped file that is on this computer.

#### Scenario: Hidden files
- **WHEN** the dropped folder holds `.DS_Store` and the browser does not name it
- **THEN** the folder is still found
