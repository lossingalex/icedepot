# move-files Specification (delta)

## MODIFIED Requirements

### Requirement: The archived path counts for local files
The archive plan, the safe-to-delete report, the audit and the delete of a file by its key SHALL use the path a file was archived from. The delete of a folder or of chosen files SHALL use the place shown (specs/archive-delete).

#### Scenario: Archived again after a move
- **WHEN** the files of the folder `trips` were moved elsewhere and the user archives `trips` again unchanged
- **THEN** nothing is uploaded, and the report lists the local files as safe to delete
