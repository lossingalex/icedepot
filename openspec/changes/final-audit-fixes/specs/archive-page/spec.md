## MODIFIED Requirements

### Requirement: Safe to delete is checked again
The report SHALL be made again, from the folder and the catalog as they are, after a sync of the catalog (catalog-sync), each time the page or the note is opened, and the page SHALL say when the files were checked. What the run read of a file SHALL count as long as its size and modified time are the same. When that cannot be done, or the folder is gone, nothing SHALL be called safe.

#### Scenario: A file changed after the upload
- **WHEN** a file of the folder is changed, or a new one added, and the page is opened again
- **THEN** that file is listed as one to keep, and the folder is not called safe to delete

#### Scenario: Deleted from the archive
- **WHEN** an archived copy is deleted from the archive and the page is opened again
- **THEN** the file on this computer is listed as not archived, and is not in the note

#### Scenario: An edit that kept its date
- **WHEN** a file was edited in place with its size and date kept, the review found the change, and its upload failed or was stopped
- **THEN** the page and the note do not call that file safe

#### Scenario: Folder that cannot be read
- **WHEN** the folder is on a network share that went away, or its permission was taken back
- **THEN** the page opens and says that IceDepot could not check it now

#### Scenario: Folder gone
- **WHEN** the user deleted the folder and opens the page again
- **THEN** the page says that the folder is not on this computer any more, and leads to its files in the library

#### Scenario: Not synced
- **WHEN** the archive cannot be reached when the page is opened
- **THEN** the page says that the files were not checked against the archive just now, and how old its catalog is

### Requirement: Suggested collection names
The collection name field SHALL suggest, sorted by name, the collections of the last archived bucket as the Folders page shows them, whether the user typed their name or it came from the folder, and the collections of the folders under review. The user SHALL be able to pick one or to type a new name. Names that cannot be a collection name SHALL be left out. The names SHALL come from this computer only, without an AWS call, and when the catalog cannot be read the form SHALL still open.

#### Scenario: Reuse a collection
- **WHEN** the folder `2019` was archived with no name typed, another one was archived as `Family`, and the user opens the archive page
- **THEN** the field suggests `2019` and `Family`, and a folder archived with `Family` picked goes to that collection

#### Scenario: New collection
- **WHEN** the user types a name that is not in the list
- **THEN** the files go to a new collection of that name

#### Scenario: Folder still under review
- **WHEN** a folder under review is to go to the collection `Trips`, and nothing was uploaded yet
- **THEN** the field suggests `Trips` for the next folder

#### Scenario: Catalog that cannot be read
- **WHEN** the local catalog cannot be opened
- **THEN** the archive page opens, without the names of the archive

#### Scenario: After sorting
- **WHEN** every file of the collection `DCIM` was moved to `Family`
- **THEN** the field suggests `Family` and not `DCIM`

### Requirement: Folder browser
The app SHALL offer its own folder browser at `/archive/browse` that lists the folders and the files inside a folder, starting at the user's home folder, with a link to the parent folder and a button that puts the shown folder in the archive form. Listing SHALL only read names. A path that is not a readable folder SHALL show a message instead of a listing.

#### Scenario: Browse to a folder
- **WHEN** the user opens the folder browser and follows a subfolder link
- **THEN** the page lists that subfolder's own folders and offers to choose it

#### Scenario: Not a folder
- **WHEN** the browser is asked for a path that does not exist
- **THEN** the page says the folder cannot be opened and lists nothing

#### Scenario: A path that no folder can have
- **WHEN** the browser is asked for a path with a null character
- **THEN** the page says the folder cannot be opened
