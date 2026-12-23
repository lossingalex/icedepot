## ADDED Requirements

### Requirement: Catalog version 6
Catalog version 6 SHALL record for each object the place where it is shown, a collection and a path, apart from the ones it was archived from, and none for an object that was never moved. It SHALL record the names of the move records followed, per bucket. The search index SHALL hold both places. Upgrading a version 5 catalog SHALL keep every record, with no object moved. Archiving a file again under a key SHALL show it where it is archived.

#### Scenario: Upgrade from version 5
- **WHEN** a version 5 catalog with the verified object `data/photos/samui/IMG_1.jpg` is opened for writing
- **THEN** it is at version 6, and the object shows at `photos/samui/IMG_1.jpg`

### Requirement: Only usable places come in
When one bucket's records are replaced by another catalog's, a place shown that is not a usable path (an empty, `.` or `..` part, a NUL character, or over 1,024 bytes) SHALL NOT be kept: the object SHALL show where it was archived from.

#### Scenario: Planted place
- **WHEN** an incoming catalog shows `data/photos/a.jpg` at `photos/../../a.jpg`
- **THEN** the replaced records show it at `photos/a.jpg`
