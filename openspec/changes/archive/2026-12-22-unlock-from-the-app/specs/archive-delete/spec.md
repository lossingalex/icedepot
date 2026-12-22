## MODIFIED Requirements

### Requirement: Lock and snapshot
A delete SHALL hold the archive lock in `icedepot.json` while it runs, save a catalog snapshot afterwards when the catalog changed (a file deleted, or a record left missing), also when the run stopped on an error part way, and release the lock. When another computer holds the lock, nothing SHALL be deleted, and the page SHALL link to the unlock page for a lock left behind.

#### Scenario: Lock held elsewhere
- **WHEN** another computer holds the archive lock
- **THEN** IceDepot says so and deletes nothing, and the page links to the unlock page

#### Scenario: Stopped part way
- **WHEN** the original of a file was removed and the run then stopped on an error
- **THEN** a catalog snapshot is saved before the lock is released
