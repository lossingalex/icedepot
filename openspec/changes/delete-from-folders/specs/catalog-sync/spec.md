# catalog-sync Specification (delta)

## MODIFIED Requirements

### Requirement: Sync only touches the catalog
A sync SHALL NOT write, change or delete anything under `data/`. Under `_manifests/` it SHALL only add the manifests of runs cut off, and it SHALL NOT touch any local file other than the catalog, its kept copy and `catalog-sync.json`.

#### Scenario: Merge leaves data alone
- **WHEN** a sync merges two catalogs
- **THEN** the objects under `data/` and `_manifests/` are the same as before

## ADDED Requirements

### Requirement: Runs cut off are finished before a sync saves
Before a sync saves a snapshot, and after its merge if it merges, it SHALL finish the batches that this computer's catalog holds as unfinished, as an archive run does, so that every path in a saved catalog is also in a manifest. The sync SHALL say which it finished and which it could not, and go on. The batch of a run that is still at work in this process SHALL be left alone.

#### Scenario: Power cut during an archive run
- **WHEN** the power goes before a run writes its manifest, and IceDepot is opened again on that computer
- **THEN** the sync writes the manifest and saves the catalog, and a merge on another computer knows every path of that run
