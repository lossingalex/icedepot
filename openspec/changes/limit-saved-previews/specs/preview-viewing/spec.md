## ADDED Requirements

### Requirement: Limit on the saved previews
The local preview cache SHALL have a maximum size, 5 GB by default (1 GB = 10^9 bytes), which the user can set to a whole number of GB from 1 to 1,000. When the saved copies take more, IceDepot SHALL remove the copies used longest ago until they take at most 90% of the limit. Showing a copy SHALL count as using it.

#### Scenario: The limit is reached
- **WHEN** a downloaded preview brings the cache over its limit
- **THEN** the copies looked at longest ago are removed until the cache takes at most 90% of the limit

#### Scenario: An old picture that is looked at often
- **WHEN** a preview was downloaded first of all and was shown again an hour ago, and the limit is reached
- **THEN** it stays, and copies not shown since are removed

#### Scenario: A removed picture is opened again
- **WHEN** the user opens a file whose saved preview was removed
- **THEN** the preview is downloaded from the bucket again and shown

### Requirement: Copies that stay
A copy used in the last 5 minutes SHALL stay, even when the cache is then over its limit. A copy that cannot be removed SHALL be skipped without an error for the user.

#### Scenario: Two programs make room
- **WHEN** `icedepot settings` and the web app make room at the same moment
- **THEN** a copy the other one removed counts as room, and no more copies go than needed

#### Scenario: Removed at the moment it is shown
- **WHEN** a copy is removed just when its picture is asked for
- **THEN** the preview is downloaded again and shown

#### Scenario: Pictures on the page
- **WHEN** the limit is reached while a page loads its pictures
- **THEN** none of the pictures just shown is removed

### Requirement: Only saved previews are ever removed
To keep the limit, IceDepot SHALL remove only regular files at `previews/<first two characters of the SHA-256>/<SHA-256>/<name>` in the app data folder, where the name is one it gives to a saved copy, and the folders of these copies once they are empty. It SHALL NOT follow, count or remove a link inside that folder (a symbolic link, or a junction on Windows), SHALL NOT change what one leads to, SHALL NOT count or remove any other file, and SHALL NOT remove anything from the bucket.

#### Scenario: A file of the user in the folder
- **WHEN** the user has put `holiday.jpg` in the previews folder and the limit is reached
- **THEN** `holiday.jpg` is still there and unchanged

#### Scenario: A link in the folder
- **WHEN** a file or folder in the previews folder is a link to another place on the disk
- **THEN** the link and what it leads to are left alone

### Requirement: The limit is kept without holding up pages
While the web app runs, IceDepot SHALL check the size of the cache in the background, so no preview waits for it: on the first download of a run, when the copies known and those downloaded since pass the limit, and after downloads of a tenth of the limit. `icedepot preview` SHALL check it after a download.

#### Scenario: Scrolling through a large folder
- **WHEN** the previews of a page are downloaded and the limit is reached
- **THEN** each preview is sent as soon as it is downloaded, and older copies are removed meanwhile

### Requirement: Any good copy is used
A cached copy of the right size SHALL be used under any of its names (`<variant>.<extension>`, `.1.`, `.2.`), also when an earlier one is missing. A damaged copy SHALL go like any other when room is made.

#### Scenario: The damaged copy was removed
- **WHEN** `p512.webp` was removed to make room and a good copy is at `p512.1.webp`
- **THEN** that copy is served without reading the bucket

### Requirement: A preview keeps its identity
The preview route SHALL give an `ETag` that depends only on the content and the variant.

#### Scenario: Seeking in a clip after a minute
- **WHEN** a clip was marked as used since the browser loaded its start, and the browser asks for another range of the same `ETag`
- **THEN** the server answers 206 with that range

## MODIFIED Requirements

### Requirement: Local preview cache
IceDepot SHALL keep a local copy of each thumbnail or preview it fetches, in the app data folder at `previews/<first two characters of the SHA-256>/<SHA-256>/<variant>.<extension>`, and SHALL use that copy instead of the bucket afterwards when it has the size the catalog records, for as long as the limit on the saved previews lets it stay. A download SHALL be written into a temporary folder and put in place in one step when complete, so a stopped download never leaves a partial copy in use.

#### Scenario: Second view
- **WHEN** the same preview is asked for twice
- **THEN** the bucket is read once

### Requirement: Cached copies of the wrong size
When a cached copy has another size than the catalog records, IceDepot SHALL not replace it, and SHALL fetch a new copy beside it (`<variant>.1.<extension>`, then `.2.`), up to three copies, and SHALL say so when all three are damaged. A downloaded object of another size than the catalog records SHALL be refused and not cached.

#### Scenario: Copy written part way
- **WHEN** the cache holds a copy of a `p512` preview that is shorter than the size the catalog records
- **THEN** the preview is fetched again into `p512.1.webp`, served from there, and the short copy is left as it is
