## MODIFIED Requirements

### Requirement: Thumbnails after verification
IceDepot SHALL read a photo's or video's media metadata and make its thumbnails before uploading the original. It SHALL upload the thumbnails, and record the media and thumbnails in the catalog, only once the original is verified, including an original found already stored by an earlier run. A file that is not verified SHALL leave no thumbnail and no media record. A verified file SHALL be in the manifest even when the run stops while its thumbnails are stored.

#### Scenario: Photo archived
- **WHEN** `a.jpg` is uploaded and verified
- **THEN** its `s256.webp` is in `_thumbs/`, and the catalog holds its media record and its thumbnail

#### Scenario: Upload fails
- **WHEN** the upload of `a.jpg` fails
- **THEN** no thumbnail is stored for it and the catalog holds no media record for it

#### Scenario: Stopped during the thumbnails
- **WHEN** the user stops the run while the thumbnail of the verified `a.jpg` is being stored
- **THEN** the run's manifest lists `a.jpg`
