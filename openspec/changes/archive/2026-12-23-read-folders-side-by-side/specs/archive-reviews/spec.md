## RENAMED Requirements

- FROM: `### Requirement: Two folders at work share the free space`
- TO: `### Requirement: Folders at work share the free space`

## MODIFIED Requirements

### Requirement: Add folders to the list
The archive page SHALL add each submitted folder, or chosen files of a folder, to a list, at any time, also while others are reviewed or uploaded. IceDepot SHALL review the folders of the list in the background, up to 4 side by side, in the order they were added; the others SHALL wait for their turn. The same folder with the same choices SHALL NOT be listed twice: it SHALL be looked at again.

#### Scenario: Three folders
- **WHEN** the user adds three folders one after the other
- **THEN** the page lists the three at once, all being read, and each shows its result when its own review ends

#### Scenario: Added during an upload
- **WHEN** the user adds a folder while another one is uploaded
- **THEN** the upload goes on and the new folder is read meanwhile

#### Scenario: Big and small folder
- **WHEN** the user adds a folder with 26,000 files and then one with 50
- **THEN** both are read at once, and the small one can be answered and uploaded while the big one is still read

#### Scenario: Fifth folder
- **WHEN** four folders are being read and the user adds another one
- **THEN** it waits, says so, and is read as soon as one of the four is done

### Requirement: Uploads one after the other
IceDepot SHALL upload the folders agreed to one after the other, in the order of the answers, and SHALL never write to the bucket or the catalog for two of them, or for a sync or an audit beside them, at the same time. A review made during an upload SHALL leave out the catalog sync; reviews that end together SHALL sync one after the other. The user SHALL be able to take back a folder that waits for its turn.

#### Scenario: Two answers
- **WHEN** the user presses the button of two folders
- **THEN** the second waits, says so, and is uploaded when the first is done

#### Scenario: Review during a long sync
- **WHEN** a review is made while a sync writes a big catalog for longer than a few seconds
- **THEN** the review waits for the catalog, up to about two minutes, instead of failing

### Requirement: Folders at work share the free space
Several folders may be read while another is uploaded. The free space check of one SHALL leave out what the others still have to download to the same disk. When several are read, the first of the list SHALL get the room, unless it has not asked for it within a minute. When the others are why there is no room, the page SHALL say so, and to free up space.

#### Scenario: Room for one
- **WHEN** an upload still has to download 2 GB, the disk has 2.5 GB free, and a folder with online-only files is reviewed
- **THEN** no file of that folder is read, and the page says that other folders at work still need 2 GB

#### Scenario: Two at the same moment
- **WHEN** two folders start together, as after a restart, and the disk has room for the online-only files of one
- **THEN** the first of the list is read, also when it takes longer to list its files, and the other says why it is not

## ADDED Requirements

### Requirement: Folders share the downloads
The folders at work SHALL share the 8 downloads at a time that one folder may have when online-only files are read, in equal parts. When another folder starts, the downloads under way SHALL end first, so there can be more than 8 for a short while. A folder SHALL use more again when others are done.

#### Scenario: Two online-only folders
- **WHEN** two folders with online-only files are read at once
- **THEN** each downloads 4 files at a time, and the second one 8 when the first is done
