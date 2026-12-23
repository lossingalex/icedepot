## ADDED Requirements

### Requirement: Collection name in sight
The part of the archive form with the collection name and the preview choices SHALL be open when the page opens.

#### Scenario: Open the archive page
- **WHEN** the user opens `/archive`
- **THEN** the collection name field is shown without a click

### Requirement: Suggested collection names
The collection name field SHALL suggest, sorted by name, the collections of the last archived bucket, whether the user typed their name or it came from the folder, and the collections of the folders under review. The user SHALL be able to pick one or to type a new name. Names that cannot be a collection name SHALL be left out. The names SHALL come from this computer only, without an AWS call, and when the catalog cannot be read the form SHALL still open.

#### Scenario: Reuse a collection
- **WHEN** the folder `2019` was archived with no name typed, another one was archived as `Family`, and the user opens the archive page
- **THEN** the field suggests `2019` and `Family`, and a folder archived with `Family` picked goes to that collection

#### Scenario: New collection
- **WHEN** the user types a name that is not in the list
- **THEN** the files go to a new collection of that name

#### Scenario: Folder still under review
- **WHEN** a folder under review is to go to the collection `Trips`, and nothing was uploaded yet
- **THEN** the field suggests `Trips` for the next folder

#### Scenario: Catalog that cannot be read
- **WHEN** the local catalog cannot be opened
- **THEN** the archive page opens, without the names of the archive
