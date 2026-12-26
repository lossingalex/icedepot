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
