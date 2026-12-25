## MODIFIED Requirements

### Requirement: Archive the chunk
The import SHALL archive the chunk folder with the archive flow of `icedepot archive` (sign-in and bucket checks, estimate, confirmation unless `--yes`, upload, verification, report), into the folder `apple-photos` of the archive or the one given with `--folder`, which can be a path, so the keys are `data/<folder>/YYYY/YYYY-MM-DD/<name>`.

#### Scenario: Keys
- **WHEN** a chunk holding `2019/2019-07-14/IMG_0001.HEIC` is archived
- **THEN** the file is at `data/apple-photos/2019/2019-07-14/IMG_0001.HEIC`
