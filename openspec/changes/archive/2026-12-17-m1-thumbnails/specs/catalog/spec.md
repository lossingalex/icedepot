## ADDED Requirements

### Requirement: Catalog version 3
Catalog version 3 SHALL add a `media` table (object ID, kind `photo`, `video` or `other`, capture date, where the date came from, width, height, duration in seconds, camera, lens, latitude, longitude, place) and a `thumbs` table (object ID, variant, key, bytes). Upgrading a version 2 catalog SHALL keep every record; existing objects SHALL have no media or thumbnail rows.

#### Scenario: Upgrade from version 2
- **WHEN** a version 2 catalog with one verified object is opened for writing
- **THEN** it is at version 3, the object is still there, and it has no media or thumbnail rows

### Requirement: Media and thumbnail records
The catalog SHALL keep one media record per object and one thumbnail record per object and variant. Recording them again for the same object (and variant) SHALL replace the earlier record. Looking up an object SHALL return its media record and its thumbnails.

#### Scenario: Recorded twice
- **WHEN** the media record and the `s256` thumbnail of an object are recorded twice
- **THEN** the object has one media record and one `s256` thumbnail, with the later values
