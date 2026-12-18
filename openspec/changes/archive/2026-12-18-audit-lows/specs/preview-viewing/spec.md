## MODIFIED Requirements

### Requirement: Local preview cache
IceDepot SHALL keep a local copy of each thumbnail or preview it fetches, in the app data folder at `previews/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>`, and SHALL use that copy instead of the bucket afterwards when it has the size the catalog records. A download SHALL be written into a temporary folder and put in place in one step when complete, so a stopped download never leaves a partial copy in use.

#### Scenario: Second view
- **WHEN** the same preview is asked for twice
- **THEN** the bucket is read once

## ADDED Requirements

### Requirement: Cached copies of the wrong size
When a cached copy has another size than the catalog records, IceDepot SHALL leave it where it is and fetch a new copy beside it (`<variant>.1.<extension>`, then `.2.`), up to three copies, and SHALL say so when all three are damaged. A downloaded object of another size than the catalog records SHALL be refused and not cached.

#### Scenario: Copy written part way
- **WHEN** the cache holds a copy of a preview that is shorter than the size the catalog records
- **THEN** the preview is fetched again into `p1600.1.webp`, served from there, and the short copy is left as it is
