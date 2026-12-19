## MODIFIED Requirements

### Requirement: Thumbnails matched by content
For every object of the bucket being read with no thumbnail recorded, the rebuild SHALL record the `s256`, `poster`, `p512`, `p1024`, `p1600`, `clip480-5s` and `clip480` thumbnails and previews found under `_thumbs/` for its SHA-256, only at their standard key `_thumbs/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>`.

#### Scenario: Recovered photo with a thumbnail
- **WHEN** a photo is recovered from its object metadata and `_thumbs/<first two characters of the SHA-256>/<sha>/s256.webp` exists for its content
- **THEN** the rebuilt catalog records that thumbnail for it

#### Scenario: Recovered video with a 5-second clip
- **WHEN** a video is recovered and `_thumbs/<first two characters of the SHA-256>/<sha>/clip480-5s.mp4` exists for its content
- **THEN** the rebuilt catalog records that clip for it

#### Scenario: Thumbnail at another key
- **WHEN** an object is under `_thumbs/` for the photo's SHA-256 with a wrong prefix or extension, such as `_thumbs/00/<sha>/s256.mp4`
- **THEN** the rebuilt catalog does not record it
