## MODIFIED Requirements

### Requirement: Check before the upload
Just before it uploads a folder, IceDepot SHALL list its files again, read those that changed, and plan again. When a file was changed, added or removed since the review, more would be uploaded than the user agreed to, or the archive is in another region than the one whose prices were shown, IceDepot SHALL upload nothing, show the new review with what changed, and wait for a new answer.

#### Scenario: New photo in the folder
- **WHEN** a photo was added to the folder between the review and the upload
- **THEN** nothing is uploaded, and the page says that 1 file was changed, added or removed and shows the new numbers

#### Scenario: No room for the downloads
- **WHEN** the disk has no room for the online-only files the upload has to download
- **THEN** nothing is uploaded and the page says how much space is needed

#### Scenario: Nothing changed
- **WHEN** no file changed since the review
- **THEN** no file is read again and the upload starts

#### Scenario: Other region
- **WHEN** a folder was reviewed before the sign-in at the prices of one region, and the user signs in to an archive in another one and presses the upload button
- **THEN** nothing is uploaded, and the page names both regions and shows the new price

#### Scenario: The rules changed
- **WHEN** the user changes what to leave out in Settings after the review, and files of the folder are left out or taken in because of it
- **THEN** nothing is uploaded, and the new review says that what to leave out was changed
