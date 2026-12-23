## ADDED Requirements

### Requirement: Lock ids
IceDepot SHALL accept a lock only when its id is 1 to 64 plain letters and digits, as the ones it makes. An `icedepot.json` with another lock id SHALL be reported as unreadable.

#### Scenario: Odd id
- **WHEN** the lock in `icedepot.json` has an id with a line break or half of a character pair
- **THEN** the unlock page opens and says the file is damaged, and `icedepot unlock` can replace it
