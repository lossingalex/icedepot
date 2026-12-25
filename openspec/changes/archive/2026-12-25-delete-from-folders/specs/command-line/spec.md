# command-line Specification (delta)

## ADDED Requirements

### Requirement: Delete by place on the command line
`icedepot delete --place PLACE`, which can be given several times, SHALL delete a folder or a file by the place `icedepot folders` shows, with the rules of a delete by place (specs/archive-delete). It SHALL print the plan, then ask for the word `delete` when a file leaves the archive, and for a yes when every file stays. It SHALL exit with a non-zero status when nothing was changed or the run stopped part way. Keys and `--place` together SHALL be refused.

#### Scenario: Folder
- **WHEN** the user runs `icedepot delete --place trips/Samui` and types `delete`
- **THEN** the files found nowhere else are deleted, the others stay at their other places, and the command prints how many of each

#### Scenario: Nothing there
- **WHEN** no archived file is at the place given
- **THEN** the command says so and exits with a non-zero status

### Requirement: The report comes after the catalog is saved
`icedepot archive` SHALL print what is safe to delete, also between chunks, only after it saved the catalog, which takes in what another computer changed. When the catalog cannot be saved, it SHALL say when it last matched the bucket, and that a file deleted on another computer since then may still be listed as safe to delete.

#### Scenario: Deleted on another computer meanwhile
- **WHEN** the archive holds the photos of `work` in `family`, `icedepot archive work` waits for the answer to its question, and another computer deletes `family`
- **THEN** the report does not call the photos of `work` safe to delete
