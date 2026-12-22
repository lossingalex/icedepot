## ADDED Requirements

### Requirement: The album is read back
After adding items, the import SHALL read the album "IceDepot: archived" back from Photos. An item that is not in it SHALL be listed as not added, with the reason that Photos did not take it, and SHALL NOT be counted as added, and the command SHALL exit with a non-zero status. When adding or reading back fails, the import SHALL say what failed, that the items are archived, and that running the command again adds them.

#### Scenario: Shared item
- **WHEN** an archived item is a shared photo that Photos does not let into an album
- **THEN** it is listed as not added, the other items are counted as added, and the command exits with a non-zero status

#### Scenario: Album step fails
- **WHEN** Photos refuses to add items to the album
- **THEN** the command exits with a non-zero status, names the error, and says the items are archived and to run it again

### Requirement: Edits are kept
The export of an item edited in Photos SHALL also hold its edits file, `<name>.AAE`, beside the original when Photos has one. Without `--edited`, the import and its dry run SHALL say how many selected items are edited and that the edited picture itself is kept only with `--edited`. With `--edited`, an edited item whose edited version was not written SHALL be listed with the reason and left out of the album.

#### Scenario: Edited item without the option
- **WHEN** an edited photo `IMG_0001.JPG` is imported without `--edited`
- **THEN** `IMG_0001.AAE` is archived beside it, and the command says one item is edited and names `--edited`

#### Scenario: Edited version not written
- **WHEN** the import runs with `--edited` and Photos does not write the edited version of an item
- **THEN** the item is not added to the album and is listed

### Requirement: Failed items are tried last
The import SHALL remember in the app data folder which items it could not export, verify or put in the album, and SHALL select them after the items with fewer failures, the oldest first among equals. An item added to the album SHALL be forgotten. When no file of a chunk of several items was verified, only the items that could not be exported SHALL count as failed. A record that cannot be read SHALL only lose this order.

#### Scenario: First item always fails
- **WHEN** the oldest item cannot be exported and fills a chunk on its own
- **THEN** the next run exports the item after it

#### Scenario: Upload declined
- **WHEN** the user declines the upload of a chunk of several exported items
- **THEN** the next run starts with the same items
