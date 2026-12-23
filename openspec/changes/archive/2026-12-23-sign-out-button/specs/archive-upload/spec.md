# archive-upload

## MODIFIED Requirements

### Requirement: Batch manifest
After the files of a batch are processed, IceDepot SHALL write `_manifests/<batch-id>.jsonl.gz` in `STANDARD`: gzip-compressed UTF-8 JSON lines, one per object verified in the batch (`"type": "object"`) and one per alias recorded (`"type": "alias"`). A batch that recorded nothing SHALL write no manifest. A batch whose manifest could not be written SHALL stay unfinished, and the next archive run SHALL write it.

#### Scenario: Manifest written
- **WHEN** a batch uploads `a.jpg` and records `copy/a.jpg` as its alias
- **THEN** the bucket holds the batch's manifest with one object line for `a.jpg` and one alias line for `copy/a.jpg`

#### Scenario: Manifest cannot be written
- **WHEN** S3 refuses the manifest upload
- **THEN** the objects stay verified in the catalog and the run says the manifest was not written

#### Scenario: Manifest written by the next run
- **WHEN** the manifest of a batch could not be written, and the person archives again
- **THEN** that run writes the manifest of the earlier batch first, with its objects and its aliases
