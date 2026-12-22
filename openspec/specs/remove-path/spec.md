# remove-path Specification

## Purpose

Defines how the user takes one recorded path of an archived file out of the records, when the same file was found in several places, without deleting the archived file.

## Requirements

### Requirement: Remove one path of an archived file
IceDepot SHALL let the user remove one of the other paths recorded for an archived file. The archived object, its thumbnails and previews, its stored path and its remaining paths SHALL stay, and no local file SHALL be read or changed. The path the file is stored under SHALL be refused, with the reason.

#### Scenario: One of three paths
- **WHEN** a file stored as `photos/a.jpg` is also recorded at `photos/copy/a.jpg` and `photos/old/a.jpg`, and the user removes `photos/copy/a.jpg`
- **THEN** the file is still archived, with the paths `photos/a.jpg` and `photos/old/a.jpg`

#### Scenario: Stored path
- **WHEN** the user asks to remove `photos/a.jpg`
- **THEN** nothing changes and IceDepot says that only deleting the file removes that path

#### Scenario: Local copy at the removed path
- **WHEN** a path was removed and the local copy there still exists
- **THEN** the safe-to-delete report lists that copy as not archived

### Requirement: Record of a removed path
Before the catalog changes, IceDepot SHALL take the archive lock and write a record under `_deletions/` that names the file's key and the path and deletes no file. When the record cannot be written, nothing SHALL change. Afterwards IceDepot SHALL save a catalog snapshot.

#### Scenario: Record refused
- **WHEN** S3 refuses the record
- **THEN** the path stays recorded and the lock is given back

### Requirement: Removed paths stay removed
A catalog rebuild and a merge with another computer's catalog SHALL leave out a path named in such a record, unless an archive run that started after the removal recorded it again.

#### Scenario: Rebuild from manifests
- **WHEN** the catalog is rebuilt from manifests that still list the removed path
- **THEN** the rebuilt catalog does not hold it

#### Scenario: Archived again
- **WHEN** the user archives the folder again after the removal
- **THEN** the path is recorded again, and a rebuild keeps it

### Requirement: Remove a path from the command line and the page
`icedepot remove-path KEY PATH` SHALL say what goes and what stays, and ask before it changes anything unless `--yes` is given. The delete page SHALL list the other paths of the file, each with a button that removes only that path, and SHALL check the CSRF token. Neither needs the admin role.

#### Scenario: From the page
- **WHEN** the user presses "Remove this path" beside `phone/a.jpg`
- **THEN** the page says that the path is no longer recorded and that the archived file stays
