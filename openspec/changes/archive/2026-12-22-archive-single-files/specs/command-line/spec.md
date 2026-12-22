## ADDED Requirements

### Requirement: Archive chosen files
`icedepot archive` SHALL take one folder, or one or more files of the same folder. For files, the collection SHALL be the name of their folder unless `--collection` is given, and each file SHALL get the key it has when the whole folder is archived. `--chunked` with files SHALL be refused.

#### Scenario: Files, then their folder
- **WHEN** the user archives `2019/a.jpg`, then the folder `2019`
- **THEN** `a.jpg` is stored as `data/2019/a.jpg` and the second run finds it already archived
