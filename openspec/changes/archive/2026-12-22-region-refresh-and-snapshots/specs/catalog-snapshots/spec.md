## REMOVED Requirements

### Requirement: The newest 30 snapshots are kept
**Reason**: 10 snapshots are enough to recover from a damaged one, and each is a full copy of the catalog.
**Migration**: None. The next save removes the snapshots older than the newest 10.

## ADDED Requirements

### Requirement: The newest 10 snapshots are kept
After saving a snapshot, IceDepot SHALL remove the snapshots older than the newest 10. It SHALL only remove keys under `_catalog/` that match the snapshot name, and SHALL never write or delete under `data/`. A removal that fails SHALL be reported and SHALL NOT undo the save.

#### Scenario: Eleventh snapshot
- **WHEN** the bucket holds 10 snapshots and another file under `_catalog/`, and a new snapshot is saved
- **THEN** the oldest snapshot is removed, 10 snapshots remain, and the other file is still there

#### Scenario: Older IceDepot kept more
- **WHEN** the bucket holds 30 snapshots and a new one is saved
- **THEN** the newest 10 remain
