## ADDED Requirements

### Requirement: Files from Apple Photos
When files to delete came from the Apple Photos import, the plan SHALL say how many, before the delete, and that photos still in Photos have to be taken out of the album "IceDepot: archived" there. After the delete, the result SHALL say it again for the files that left the archive. This SHALL count for each way to delete, on the pages and in the terminal. IceDepot SHALL change nothing in Photos.

#### Scenario: Delete an imported folder
- **WHEN** two photos were imported from Apple Photos and the person deletes their folder from the archive
- **THEN** the page says before and after the delete that 2 files came from Apple Photos, and to take them out of the album "IceDepot: archived"

#### Scenario: Other files
- **WHEN** none of the files came from Apple Photos
- **THEN** nothing is said about Photos
