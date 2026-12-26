# restore-requests Specification Delta

## ADDED Requirements

### Requirement: Several folders into the basket
The user SHALL be able to add several folders and files in one step. A file that is in it twice SHALL be added once. When not every file fits, the page SHALL say how many were added and how many did not fit.

#### Scenario: Two folders and a file
- **WHEN** the user ticks two folders with 3 and 2 files and one more file, and adds them
- **THEN** the basket holds the 6 files, and the page says "6 files added to the restore basket"

#### Scenario: Basket full
- **WHEN** the basket is empty and the user adds folders with 1,200 files together
- **THEN** the page says that 1,000 files were added, that 200 did not fit, and what to do about it

### Requirement: The rest of a folder in the next basket
When whole folders, a month or a search are added, IceDepot SHALL leave out the files that are already being restored or ready to download, and SHALL say how many these are. A file chosen by itself SHALL be added all the same. So adding the same folders again after a request SHALL take the files that did not fit before. A file asked for so long ago that its copy has ended SHALL be added again, also when nobody looked at that request since.

#### Scenario: The same folders again
- **WHEN** 1,000 of the 1,200 files of two folders were requested, and the user adds the two folders again
- **THEN** the new basket holds the other 200, and the page says that 1,000 files are already being restored or ready to download

#### Scenario: A file ticked by itself
- **WHEN** the user ticks one of these 1,000 files and adds it
- **THEN** it is in the basket
