## MODIFIED Requirements

### Requirement: Manifest lines
An object line SHALL hold the key, collection, relative path, size, SHA-256, modified time, CRC64NVME, version ID, storage class, batch ID and the batch named in the object's metadata. The object line of a photo, video or PDF SHALL also hold its media metadata and the key and size of each thumbnail stored for it. An alias line SHALL hold the object's key, the collection, the relative path, the modified time of the file found there and the batch ID.

#### Scenario: Object line
- **WHEN** `a.jpg` is uploaded and verified in batch `B`
- **THEN** its manifest line holds its key, collection, `a.jpg`, size, SHA-256, modified time, CRC64NVME, version ID, `DEEP_ARCHIVE`, and `B` as both batch ID and the batch from its metadata

#### Scenario: Photo with its media and thumbnail
- **WHEN** the photo `a.jpg` is uploaded, verified and its thumbnail stored
- **THEN** its manifest line also holds its kind, capture date and where it came from, width and height, and the key and size of `s256.webp`

#### Scenario: Alias line
- **WHEN** `copy/a.jpg` is recorded as an alias of `a.jpg` in batch `B`
- **THEN** its manifest line holds the key of `a.jpg`, the collection, `copy/a.jpg`, its modified time and `B`
