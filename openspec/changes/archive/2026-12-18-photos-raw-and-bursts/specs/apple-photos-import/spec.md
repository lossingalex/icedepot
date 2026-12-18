## MODIFIED Requirements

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
