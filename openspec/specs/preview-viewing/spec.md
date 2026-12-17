# preview-viewing Specification

## Purpose

Show thumbnails, photo previews and video clips of archived files without a restore: from a local cache when it holds them, otherwise from `_thumbs/` in the bucket, never from `data/`.

## Requirements

### Requirement: Local preview cache
IceDepot SHALL keep a local copy of each thumbnail or preview it fetches, in the app data folder at `previews/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>`, and SHALL use that copy instead of the bucket afterwards. A download SHALL be written into a temporary folder and put in place in one step when complete, so a stopped download never leaves a partial copy in use.

#### Scenario: Second view
- **WHEN** the same preview is asked for twice
- **THEN** the bucket is read once

### Requirement: Previews come from the catalog and the bucket
IceDepot SHALL find a thumbnail or preview of a SHA-256 through the catalog's verified objects and their recorded thumbnails, and SHALL read it from the bucket recorded for that object, never requesting a restore and never reading under `data/`. An object in another bucket than the one signed in to SHALL be refused with a message.

#### Scenario: Other bucket
- **WHEN** the preview asked for belongs to an object in another bucket than the signed-in one
- **THEN** nothing is read from S3 and the message names that bucket

### Requirement: Preview route
The local web app SHALL serve `GET /previews/<SHA-256>/<variant>`, where the variant is `s256`, `poster`, `p1600` or `clip480`, with the content type of the variant and support for byte ranges, so browsers can play clips and seek in them. It SHALL sit behind the same session checks as every other page.

#### Scenario: Clip plays
- **WHEN** the browser asks for `/previews/<sha>/clip480` with a range of the first 1,000 bytes
- **THEN** the server answers 206 with those bytes and the content type `video/mp4`

### Requirement: Preview route refusals
A SHA-256 that is not 64 lower-case hex characters, an unknown variant, or a variant the catalog does not hold for that SHA-256 SHALL get a 404 with nothing read from S3. The route SHALL connect to AWS only when the cache does not hold the file.

#### Scenario: Unknown variant
- **WHEN** the browser asks for `/previews/<sha>/original`
- **THEN** the server answers 404 and reads nothing from S3

#### Scenario: Cached preview
- **WHEN** the cache already holds the asked preview
- **THEN** the server answers without connecting to AWS
