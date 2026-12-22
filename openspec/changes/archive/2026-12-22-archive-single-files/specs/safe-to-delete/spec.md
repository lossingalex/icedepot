## ADDED Requirements

### Requirement: Chosen files never make a folder safe
A report made from a scan of chosen files SHALL list the safe files one by one and SHALL NOT call their folder, or any folder, safe to delete.

#### Scenario: One file of a folder archived
- **WHEN** a folder holds `a.jpg` and `b.jpg` and the user archives only `a.jpg`
- **THEN** the report lists `a.jpg` as safe to delete and does not say that the folder is safe
