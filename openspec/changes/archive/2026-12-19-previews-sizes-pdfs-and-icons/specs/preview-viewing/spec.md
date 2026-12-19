## MODIFIED Requirements

### Requirement: Preview route
The local web app SHALL serve `GET /previews/<SHA-256>/<variant>`, where the variant is `s256`, `poster`, `p512`, `p1024`, `p1600`, `clip480-5s` or `clip480`, with the content type of the variant and support for byte ranges, so browsers can play clips and seek in them. It SHALL sit behind the same session checks as every other page.

#### Scenario: Clip plays
- **WHEN** the browser asks for `/previews/<sha>/clip480` with a range of the first 1,000 bytes
- **THEN** the server answers 206 with those bytes and the content type `video/mp4`

#### Scenario: 5-second clip
- **WHEN** the browser asks for `/previews/<sha>/clip480-5s` of a video whose 5-second clip is recorded
- **THEN** the server answers with the clip and the content type `video/mp4`

### Requirement: Cached copies of the wrong size
When a cached copy has another size than the catalog records, IceDepot SHALL leave it where it is and fetch a new copy beside it (`<variant>.1.<extension>`, then `.2.`), up to three copies, and SHALL say so when all three are damaged. A downloaded object of another size than the catalog records SHALL be refused and not cached.

#### Scenario: Copy written part way
- **WHEN** the cache holds a copy of a `p512` preview that is shorter than the size the catalog records
- **THEN** the preview is fetched again into `p512.1.webp`, served from there, and the short copy is left as it is
