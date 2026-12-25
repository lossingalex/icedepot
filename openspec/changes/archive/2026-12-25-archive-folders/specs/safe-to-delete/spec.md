## MODIFIED Requirements

### Requirement: Where did my files go note
On request, IceDepot SHALL write a plain UTF-8 text note to a path the user chooses, holding the date and time, when the files were last looked at, the source folder, the folder of the archive, the bucket, the key prefixes of the listed keys, how to get the files back with and without IceDepot, the restore wait and cost reminder, and one line per safe file from its relative path to its key. It SHALL say how many files were left out as not safe.

#### Scenario: Note saved
- **WHEN** the user asks for the note at `~/Desktop/2019-where.txt` after archiving a folder
- **THEN** that file holds the bucket, the key prefix `data/2019/`, the restore steps and one line per safe file

#### Scenario: Copy of a file from another collection
- **WHEN** the only safe file is recorded as an alias of `data/other/a.jpg`
- **THEN** the note gives `data/other/` as the key prefix

#### Scenario: Restore steps with IceDepot
- **WHEN** the note is written
- **THEN** its "How to get files back" section names `icedepot restore add`, `icedepot restore request`, `icedepot restore status` and `icedepot restore download`, the restore page, and `icedepot sync` for a computer without the catalog, and does not say that restoring is planned
