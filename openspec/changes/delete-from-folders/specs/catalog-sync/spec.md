# catalog-sync Specification (delta)

## MODIFIED Requirements

### Requirement: Sync only touches the catalog
A sync SHALL NOT write, change or delete anything under `data/`. Under `_manifests/` it SHALL only add the manifests of runs cut off, and it SHALL NOT touch any local file other than the catalog, its kept copy and `catalog-sync.json`.

#### Scenario: Merge leaves data alone
- **WHEN** a sync merges two catalogs
- **THEN** the objects under `data/` and `_manifests/` are the same as before

## ADDED Requirements

### Requirement: Runs cut off are finished before a catalog is saved
Before a snapshot is saved under the lock, and after its merge if there is one, IceDepot SHALL finish the batches that this computer's catalog holds as unfinished, as an archive run does, so that every path in a saved catalog is also in a manifest. The sync SHALL say which it finished. When a manifest cannot be written, or the run is still at work in this process, no snapshot SHALL be saved, and the message SHALL say why. A sync SHALL do this also when the catalog is the same as the bucket's.

#### Scenario: Power cut during an archive run
- **WHEN** the power goes before a run writes its manifest, and IceDepot is opened again on that computer
- **THEN** the sync writes the manifest and saves the catalog, and a merge on another computer knows every path of that run

#### Scenario: Manifest refused
- **WHEN** S3 refuses the manifest of the run
- **THEN** the sync saves no catalog and says so, and the next one tries again

#### Scenario: Catalog saved by an older IceDepot
- **WHEN** an older IceDepot saved a catalog that holds a run cut off, and this computer's catalog is the same
- **THEN** the next sync writes the manifest of that run

### Requirement: A merge is complete or not done
When S3 does not hand over a manifest or a deletion record during a merge, the merge SHALL stop, change nothing and say why. One that S3 hands over and that is not valid SHALL be listed and skipped, as in a rebuild.

#### Scenario: Deletion records not listed
- **WHEN** S3 refuses to list `_deletions/` while a computer merges
- **THEN** the local catalog and the bucket's catalog stay as they are, and the next sync merges
