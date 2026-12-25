# apple-photos-import Specification

## Purpose

Import items from the Apple Photos library on macOS: export them a chunk at a time into a staging folder, archive them with the normal flow, and mark the verified ones in Photos so the user can delete them there. Live Photos stay together.

## Requirements

### Requirement: Photos commands only on macOS with the extra
`icedepot photos albums` and `icedepot photos import` SHALL run only on macOS with the `apple-photos` extra installed. On Windows and Linux they SHALL exit with a non-zero status and say that the Apple Photos import is for macOS. On macOS without the extra they SHALL exit with a non-zero status and give the install line of the user guide, which works while IceDepot is not on PyPI. In both cases they SHALL change nothing.

#### Scenario: Linux
- **WHEN** the user runs `icedepot photos import` on Linux
- **THEN** it exits with a non-zero status, says the import is for macOS, and writes nothing

#### Scenario: Extra missing
- **WHEN** the user runs `icedepot photos albums` on macOS without osxphotos
- **THEN** it exits with a non-zero status and names the `apple-photos` extra, with the install line of the user guide on a line of its own

### Requirement: List albums
`icedepot photos albums` SHALL list the albums of the Photos library, by name, with the number of items in each.

#### Scenario: Albums
- **WHEN** the library has the albums "Trips" (3 items) and "Family" (2 items)
- **THEN** the command prints both names with their counts

### Requirement: Select items to import
`icedepot photos import` SHALL select the items of the Photos library that are in any album given with `--album`, taken on or after `--from` and on or before `--to`, or taken more than `--older-than` years ago, combining the filters given, and SHALL leave out items already in the album "IceDepot: archived". Without any filter it SHALL select every item. A Live Photo SHALL count as one item. An unknown album or a wrong date SHALL stop the command before anything is exported.

#### Scenario: Already archived
- **WHEN** an item matching the filters is in the album "IceDepot: archived"
- **THEN** it is not selected

#### Scenario: Unknown album
- **WHEN** the user gives `--album Nowhere` and no album has that name
- **THEN** the command exits with a non-zero status, names the album, and exports nothing

#### Scenario: Burst with hidden frames
- **WHEN** an item matching the filters is a burst whose other frames Photos keeps hidden
- **THEN** it is not selected, and the command says how many bursts were left out and that they stay in Photos

### Requirement: Import dry run
`icedepot photos import --dry-run` SHALL print how many items are selected, their total size, how many are Live Photos, how many are RAW+JPEG pairs and how many have their original only in iCloud, how many bursts were left out, and how many items the next chunk takes. The size of a RAW+JPEG pair SHALL count its RAW file: its size on the Mac, or a high estimate when it is only in iCloud. It SHALL export nothing, archive nothing and change nothing in Photos.

#### Scenario: Dry run
- **WHEN** the user runs `icedepot photos import --older-than 5 --dry-run`
- **THEN** the counts are printed, no folder is created and the library is not changed

#### Scenario: RAW pair only in iCloud
- **WHEN** a selected RAW+JPEG pair has its RAW file only in iCloud
- **THEN** its size counts the RAW file as several times the JPEG, so the chunk leaves room for it

### Requirement: Export a chunk to the staging folder
The import SHALL export the selected items, oldest first, until their size reaches `--chunk-gb` gigabytes (default 5), and at least one item. It SHALL first check that the staging disk has more free space than the chunk size plus 1 GB, and stop before exporting otherwise.

#### Scenario: Disk too full
- **WHEN** the staging disk has less free space than the chunk plus 1 GB
- **THEN** the command exits with a non-zero status, says how much space is needed, and exports nothing

#### Scenario: Chunk size
- **WHEN** 12 GB of items are selected and `--chunk-gb 5` is given
- **THEN** only the oldest items up to 5 GB are exported, and the command says to run again for the rest

### Requirement: Chunk folder
The import SHALL export into a new chunk folder inside the staging folder (`photos-staging` in the app data folder, or `--staging`), never into an existing folder and never over a file, and SHALL refuse a staging folder inside a Photos library.

#### Scenario: Staging inside the library
- **WHEN** the user gives `--staging` inside a `.photoslibrary` package
- **THEN** the command exits with a non-zero status and exports nothing

### Requirement: Staged file names
Each item SHALL be exported to `YYYY/YYYY-MM-DD/` of the chunk folder by its capture date, with its original file name. A second item with the same name before the extension on the same day, ignoring case, SHALL get ` (2)` (then ` (3)`) before the extension, for all its files.

#### Scenario: Same name the same day
- **WHEN** two items named `IMG_0001.JPG` were taken on the same day
- **THEN** the second is exported as `IMG_0001 (2).JPG`

### Requirement: What an export holds
Each export SHALL hold the original (downloaded from iCloud when needed), an XMP sidecar with the Photos metadata, the Live Photo video beside its still with the same name before the extension, the RAW file of a RAW+JPEG pair beside its JPEG with the same name before the extension, and with `--edited` the edited version of edited items as `<name>_edited`. An item that cannot be exported, or whose video or RAW file was not written, SHALL be listed with the reason and left out of the album.

#### Scenario: Live Photo export
- **WHEN** a Live Photo `IMG_0001.HEIC` taken on 2019-07-14 is exported
- **THEN** the chunk folder holds `2019/2019-07-14/IMG_0001.HEIC`, `2019/2019-07-14/IMG_0001.mov` and the sidecar

#### Scenario: RAW+JPEG pair
- **WHEN** a RAW+JPEG pair `IMG_0002.JPG` taken on 2019-07-14 is exported
- **THEN** the chunk folder holds `2019/2019-07-14/IMG_0002.JPG`, its RAW file such as `2019/2019-07-14/IMG_0002.CR2` and the sidecar

#### Scenario: RAW file not written
- **WHEN** the JPEG of a RAW+JPEG pair is exported and its RAW file is not
- **THEN** the item is listed as not exported in full and is not added to the album

### Requirement: Archive the chunk
The import SHALL archive the chunk folder with the archive flow of `icedepot archive` (sign-in and bucket checks, estimate, confirmation unless `--yes`, upload, verification, report), into the folder `apple-photos` of the archive or the one given with `--folder`, which can be a path, so the keys are `data/<folder>/YYYY/YYYY-MM-DD/<name>`.

#### Scenario: Keys
- **WHEN** a chunk holding `2019/2019-07-14/IMG_0001.HEIC` is archived
- **THEN** the file is at `data/apple-photos/2019/2019-07-14/IMG_0001.HEIC`

### Requirement: Album of archived items
After the archive, the import SHALL add to the Photos album "IceDepot: archived" (made when missing) each exported item whose every exported file the safe-to-delete report lists as safe. A Live Photo SHALL be added only when its still and its video were both exported and are both safe, and a RAW+JPEG pair only when both files were. A burst whose other frames Photos keeps hidden SHALL never be added. Items not added SHALL be listed with the reason.

#### Scenario: Both parts verified
- **WHEN** the still and the video of a Live Photo are verified
- **THEN** the Live Photo is added to the album once

#### Scenario: Video not verified
- **WHEN** the still of a Live Photo is verified and its video failed to upload
- **THEN** the Live Photo is not added to the album and is listed

#### Scenario: RAW not verified
- **WHEN** the JPEG of a RAW+JPEG pair is verified and its RAW file is not
- **THEN** the item is not added to the album and is listed

#### Scenario: Burst exported anyway
- **WHEN** a burst with hidden frames was exported and every exported file is verified
- **THEN** it is not added to the album and is listed with the reason

### Requirement: Deleting in Photos is the user's step
After adding items to the album, the import SHALL say that the user deletes the items of the album in Photos, which also removes them from iCloud on every device, and that IceDepot never deletes them.

#### Scenario: Album message
- **WHEN** items were added to the album
- **THEN** the command says how many, and that deleting them in Photos is up to the user

### Requirement: Verified staging copies are removed
After the album step, unless `--keep-staging` is given, the import SHALL remove from the chunk folder of this run the files it exported for the items whose every file is verified and unchanged in the archive (both files of a Live Photo), then the folders this leaves empty, and the chunk folder once empty. It SHALL keep every other file, list the kept copies with the reason, and say the originals stay in Photos.

#### Scenario: Whole chunk verified
- **WHEN** every exported item is verified
- **THEN** its copies and the empty chunk folder are removed, and the command says how many files it removed

#### Scenario: Half a Live Photo
- **WHEN** the still of a Live Photo is verified but its video is not
- **THEN** both files stay in the chunk folder and the command lists them as not verified

#### Scenario: Keep the copies
- **WHEN** the user runs the import with `--keep-staging`
- **THEN** every copy stays and the command says the user can delete the chunk folder

### Requirement: The cleanup stays in its own chunk folder
The cleanup SHALL remove nothing outside the chunk folder created by this run: not other chunk folders, not other files in the staging folder, not a file reached through a link or a path that leads outside the chunk folder. It SHALL refuse to remove anything in a folder inside a Photos library.

#### Scenario: Older chunk folder
- **WHEN** the staging folder holds an older chunk folder and a file of the user's
- **THEN** both are left as they are

#### Scenario: Link to another file
- **WHEN** an exported path in the chunk folder is a link to a file elsewhere
- **THEN** neither the link nor the file it points to is removed

### Requirement: Originals in Photos are never touched
The import SHALL never delete, move or change an item of the Photos library or its files. The only change it makes in Photos is adding archived items to the album "IceDepot: archived"; deleting them in Photos stays the user's step. The library interface the import uses SHALL offer no way to delete an item.

#### Scenario: After a cleanup
- **WHEN** a run removed the staging copies of its items
- **THEN** every item is still in the Photos library, and the archived ones are in the album

### Requirement: The album is read back
After adding items, the import SHALL read the album "IceDepot: archived" back from Photos, with one call whatever its size. An item that is not in it SHALL be listed as not added, with the reason that Photos did not take it, and SHALL NOT be counted as added, and the command SHALL exit with a non-zero status. When adding or reading back fails, the import SHALL say what failed, that the items are archived, and that running the command again adds them.

#### Scenario: Shared item
- **WHEN** an archived item is a shared photo that Photos does not let into an album
- **THEN** it is listed as not added, the other items are counted as added, and the command exits with a non-zero status

#### Scenario: Album step fails
- **WHEN** Photos refuses to add items to the album
- **THEN** the command exits with a non-zero status, names the error, and says the items are archived and to run it again

#### Scenario: Large album
- **WHEN** the album already holds 5,000 items and a chunk of 2 items is added
- **THEN** the album is read back with one call to Photos

### Requirement: Edits are kept
The export of an item edited in Photos SHALL also hold its edits file, `<name>.AAE`, beside the original when Photos has one. Without `--edited`, the import and its dry run SHALL say how many selected items are edited and that the edited picture itself is kept only with `--edited`. With `--edited`, an edited item whose edited version was not written SHALL be listed with the reason and left out of the album.

#### Scenario: Edited item without the option
- **WHEN** an edited photo `IMG_0001.JPG` is imported without `--edited`
- **THEN** `IMG_0001.AAE` is archived beside it, and the command says one item is edited and names `--edited`

#### Scenario: Edited version not written
- **WHEN** the import runs with `--edited` and Photos does not write the edited version of an item
- **THEN** the item is not added to the album and is listed

### Requirement: Failed items are tried last
The import SHALL remember in the app data folder which items it could not export, verify or put in the album, and SHALL select them after the items with fewer failures, the oldest first among equals. An item added to the album SHALL be forgotten. When no file of a chunk of several items was verified, only the items that could not be exported SHALL count as failed. A record that cannot be read SHALL only lose this order.

#### Scenario: First item always fails
- **WHEN** the oldest item cannot be exported and fills a chunk on its own
- **THEN** the next run exports the item after it

#### Scenario: Upload declined
- **WHEN** the user declines the upload of a chunk of several exported items
- **THEN** the next run starts with the same items
