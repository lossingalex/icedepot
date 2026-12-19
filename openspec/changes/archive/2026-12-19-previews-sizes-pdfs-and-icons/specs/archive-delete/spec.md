## MODIFIED Requirements

### Requirement: Thumbnail keys come from the content
The thumbnails and previews deleted with a file SHALL be only the standard keys `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>` of the file's SHA-256, for the variants `s256`, `poster`, `p512`, `p1024`, `p1600`, `clip480-5s` and `clip480` recorded for it. A recorded key that is not the standard one for its file and variant, or an unknown variant, SHALL NOT be deleted, and the plan SHALL name it.

#### Scenario: Planted key in a downloaded snapshot
- **WHEN** a snapshot made on another computer records `data/photos/b.jpg` as the `s256` of `a.jpg`, this computer syncs, and the person deletes `a.jpg`
- **THEN** the sync drops that record, and `b.jpg` keeps every version

#### Scenario: Unknown variant
- **WHEN** the catalog records a thumbnail of `a.jpg` under a variant IceDepot does not make
- **THEN** the plan names its key and the delete leaves it

#### Scenario: Previews of every size
- **WHEN** the person deletes a photo with `s256`, `p1600` and `p512` recorded
- **THEN** all three are deleted
