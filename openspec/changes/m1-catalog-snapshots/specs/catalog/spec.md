## ADDED Requirements

### Requirement: Catalog copies
IceDepot SHALL be able to copy the open catalog to bytes, and to a new file without replacing an existing file. It SHALL be able to open a catalog from bytes, with the same checks as a file (application ID, schema version) plus SQLite's integrity check, upgrading an older version in memory.

#### Scenario: Copy and open again
- **WHEN** a catalog with one object is copied to bytes and opened from those bytes
- **THEN** the opened catalog holds that object

#### Scenario: Bytes from another program
- **WHEN** bytes of an SQLite database with another application ID are opened as a catalog
- **THEN** opening fails with a message that it is not an IceDepot catalog

### Requirement: Replacing the catalog content
IceDepot SHALL be able to replace the whole content of the open catalog file with another catalog's content in one step, without moving, renaming or deleting any file.

#### Scenario: Content replaced
- **WHEN** the local catalog with one object is replaced by a catalog with two other objects
- **THEN** the local catalog file holds only those two objects
