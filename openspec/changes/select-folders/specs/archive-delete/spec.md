# archive-delete Specification Delta

## ADDED Requirements

### Requirement: Several folders at once
A delete SHALL take several folders and chosen files together, with one plan and one confirmation. The places in all of them count together: a file whose only places are in two of the folders SHALL leave the archive. The plan SHALL name the folders. A folder the person made that holds no file SHALL be named as empty and SHALL go with the others. When only empty folders are chosen, the page SHALL offer to remove them, without the word or the role, and that SHALL be undoable.

#### Scenario: Two folders and a file
- **WHEN** the person deletes the folders `trips` and `phone` and the file `docs/a.txt` together
- **THEN** one confirmation deletes all their files, and the other files of `docs` are unchanged

#### Scenario: Both places chosen
- **WHEN** a file is recorded at `phone/a.jpg` and `family/a.jpg` only, and the person deletes the folders `phone` and `family` together
- **THEN** the plan says that it leaves the archive

#### Scenario: An empty folder among them
- **WHEN** the person deletes a folder with 3 files and the empty folder `Family` together
- **THEN** the plan says that `Family` is empty and goes too, and afterwards neither shows

#### Scenario: Only empty folders
- **WHEN** the person ticks two empty folders and presses "Delete…"
- **THEN** the page says that no file is in them and offers to remove them, and "Undo" brings them back
