## ADDED Requirements

### Requirement: Catalog version 5
Catalog version 5 SHALL add a full-text search index with one entry per object: its own path (collection and relative path) and every alias path, its capture date, its type, its place, and its camera and lens. The index SHALL follow every insert, path change and delete of an object and every write to its aliases and media record, whichever code makes it. Upgrading a version 4 catalog SHALL keep every record and build the index from them in the same transaction.

#### Scenario: Upgrade from version 4
- **WHEN** a version 4 catalog with the verified object `data/photos/samui/IMG_1.jpg` is opened for writing
- **THEN** it is at version 5, the object is still there, and a search for `samui` finds it

#### Scenario: Alias added later
- **WHEN** `copies/beach.jpg` is recorded as an alias of an archived object
- **THEN** a search for `beach` finds that object

#### Scenario: Media recorded later
- **WHEN** the media record of an object is recorded with the camera `Canon EOS R6`
- **THEN** a search for `canon` finds that object
