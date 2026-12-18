# Spec Delta

## MODIFIED Requirements

### Requirement: Bucket README content
`README.txt` at the bucket root SHALL be plain ASCII text in `STANDARD`, with `icedepot-readme` (the text version) and `icedepot-schema` in its object metadata. It SHALL name the bucket and its region, say that IceDepot is not needed to get files back, and say what `data/`, `_thumbs/`, `_manifests/`, `_catalog/`, `_restores/`, `_deletions/` and `icedepot.json` hold.

#### Scenario: README written
- **WHEN** the README is written to the bucket `icedepot-123456789012-us-east-1`
- **THEN** `README.txt` is in `STANDARD`, names that bucket and `us-east-1`, and lists each top-level folder
