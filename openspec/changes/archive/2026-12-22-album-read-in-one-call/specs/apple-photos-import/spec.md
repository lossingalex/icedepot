## MODIFIED Requirements

### Requirement: The album is read back
After adding items, the import SHALL read the album "IceDepot: archived" back from Photos, with one call whatever its size. An item that is not in it SHALL be listed as not added, with the reason that Photos did not take it, and SHALL NOT be counted as added, and the command SHALL exit with a non-zero status. When adding or reading back fails, the import SHALL say what failed, that the items are archived, and that running the command again adds them.

#### Scenario: Shared item
- **WHEN** an archived item is a shared photo that Photos does not let into an album
- **THEN** it is listed as not added, the other items are counted as added, and the command exits with a non-zero status

#### Scenario: Album step fails
- **WHEN** Photos refuses to add items to the album
- **THEN** the command exits with a non-zero status, names the error, and says the items are archived and to run it again

#### Scenario: Large album
- **WHEN** the album already holds 5,000 items and a chunk of 2 items is added
- **THEN** the album is read back with one call to Photos
