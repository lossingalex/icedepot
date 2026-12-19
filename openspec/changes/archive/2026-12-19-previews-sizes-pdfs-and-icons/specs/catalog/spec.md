## MODIFIED Requirements

### Requirement: Only standard thumbnail keys come in
When one bucket's records are replaced, a thumbnail record whose variant is not `s256`, `poster`, `p512`, `p1024`, `p1600`, `clip480-5s` or `clip480`, or whose key is not `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>` of its object, SHALL NOT be kept. Each one left out SHALL be reported with its object's key, the variant and the recorded key, and the sync or rebuild that replaced the records SHALL show it as a warning.

#### Scenario: Planted thumbnail key
- **WHEN** an incoming catalog records `data/photos/b.jpg` as the `s256` of `a.jpg`
- **THEN** the replaced records keep `a.jpg` and its other thumbnails, not that record, and the sync lists it as a warning

#### Scenario: Mixed preview sizes come in
- **WHEN** an incoming catalog records `p1600`, `p512` and `clip480-5s` previews at their standard keys
- **THEN** the replaced records keep all of them
