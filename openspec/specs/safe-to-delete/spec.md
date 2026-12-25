# safe-to-delete Specification

## Purpose

Tells the user which local files and folders are verified in the archive and unchanged, so they can delete them themselves, and writes a "where did my files go" note to keep. IceDepot never deletes local files.

## Requirements

### Requirement: Safe file
A local file SHALL be listed as safe to delete only when the catalog holds a verified object in the current bucket for its collection and relative path, as the object's own path or as an alias, and the file's current size and modified time equal a value recorded for that path (at upload, or last confirmed by hash). When several objects are recorded at the path, any one in the current bucket that matches SHALL do. The report SHALL name the bucket it checked.

#### Scenario: Archived and untouched
- **WHEN** `a.jpg` was archived and verified in the current bucket, and its size and modified time have not changed
- **THEN** the report lists `a.jpg` as safe to delete, with its archive key

#### Scenario: Edited after archiving
- **WHEN** `a.jpg` was archived and then edited, so its modified time changed
- **THEN** the report lists `a.jpg` as not safe, changed since it was archived

#### Scenario: Never archived
- **WHEN** `b.jpg` has no verified object in the catalog
- **THEN** the report lists `b.jpg` as not safe, not archived

#### Scenario: Upload not verified
- **WHEN** the only object recorded for `c.jpg` is `uploading` or `missing`
- **THEN** the report lists `c.jpg` as not safe, not archived

#### Scenario: Folder listing out of date
- **WHEN** the folder listing gives the recorded size and modified time, but the file itself, read again just before the decision, has another modified time or is gone
- **THEN** the report lists the file as not safe

#### Scenario: Found through an alias
- **WHEN** `copy/a.jpg` was recorded as an alias of a verified object in the current bucket with its modified time, and it has not changed
- **THEN** the report lists `copy/a.jpg` as safe to delete, with the object's key

#### Scenario: No bucket known
- **WHEN** the report is made with no current bucket known
- **THEN** no file is listed as safe

### Requirement: Fresh details before a file is safe
Just before listing a file as safe, IceDepot SHALL read the file's size, type and modified time again from the file itself, not from the folder listing, and SHALL list it as not safe when it is no longer a regular file or its size or modified time differ.

#### Scenario: Open file on Windows
- **WHEN** the folder listing shows an older modified time than the file itself
- **THEN** the file is not listed as safe

### Requirement: Alias without a recorded time
An alias recorded without a modified time (by catalog version 1) SHALL NOT make a file safe in a report built from the catalog alone; the file SHALL be reported as archived but not confirmed, with advice to run `icedepot archive` on the folder again.

#### Scenario: Old alias
- **WHEN** `copy/a.jpg` is an alias from catalog version 1, with no modified time
- **THEN** `icedepot report` lists it as not safe and says to run the archive again to confirm it

### Requirement: An archive run records what it confirmed
When an archive run finds a file safe by its hash and the catalog does not hold the file's current modified time for that path, IceDepot SHALL record that time: as the alias's modified time for an alias, or as the time last confirmed for the object's own path, keeping the time recorded at upload. A later report from the catalog alone SHALL then find the file safe while it stays unchanged.

#### Scenario: Confirmed after a touch
- **WHEN** `a.jpg` was archived, its modified time changed without its content changing, and `icedepot archive` runs again on the folder
- **THEN** a following `icedepot report` lists `a.jpg` as safe

#### Scenario: Old alias confirmed
- **WHEN** `icedepot archive` runs on a folder with an alias from catalog version 1 whose file is unchanged
- **THEN** a following `icedepot report` lists that file as safe

### Requirement: Check against this run's hashes
At the end of an archive run, a file hashed in that run SHALL be safe when a verified object with the same SHA-256 and size is recorded at its path, and its size and modified time now equal the values read when it was hashed. Files are listed again from the folder after the uploads, so files added or removed during the run are seen.

#### Scenario: Touched but same content
- **WHEN** `a.jpg` was archived earlier, then its modified time changed without its content changing, and `icedepot archive` runs again on the folder
- **THEN** the run finds it already archived and the report lists it as safe

#### Scenario: Edited during the run
- **WHEN** `a.jpg` is hashed and archived, then edited before the report
- **THEN** the report lists `a.jpg` as not safe, changed since it was hashed

#### Scenario: Added during the run
- **WHEN** a new file appears in the folder while the archive runs
- **THEN** the report lists it as not archived and its folder as not safe

### Requirement: Safe folder
A folder SHALL be safe to delete only when every file in it, at any depth, is safe, and no entry in it was skipped, could not be read, or was ignored by a pattern other than `.DS_Store`, `._*`, `Thumbs.db` and `desktop.ini`. The chosen folder itself SHALL follow the same rule.

#### Scenario: Whole folder archived
- **WHEN** every file under the chosen folder is safe and only `.DS_Store` files were ignored
- **THEN** the report says the whole folder is safe to delete

#### Scenario: One file not archived
- **WHEN** every file under `trip/` is safe except `trip/day2/c.jpg`
- **THEN** `trip/` and `trip/day2/` are not safe, and the other safe folders and files under `trip/` are still listed

#### Scenario: Link inside the folder
- **WHEN** a folder holds a link, which IceDepot skips
- **THEN** that folder is not safe, and the report names the link as the reason

#### Scenario: Temporary file ignored
- **WHEN** a folder holds `notes.tmp`, ignored by the default `*.tmp` pattern
- **THEN** that folder is not safe, because deleting it would also delete `notes.tmp`

#### Scenario: File left out by the user's rules
- **WHEN** every file under `trip/` is archived except `trip/film.mov`, which the rules of the user leave out
- **THEN** `trip/` is not safe, and the report names `trip/film.mov` with the rule as the reason

### Requirement: Report contents
The report SHALL list the topmost safe folders, the safe files that are not inside a safe folder, and every file and entry that is not safe with its reason. It SHALL give the number and total size of safe files, and say that IceDepot did not delete anything and that the user removes the files outside the app.

#### Scenario: Nested safe folders
- **WHEN** `trip/` and `trip/day1/` are both safe
- **THEN** only `trip/` is listed as a safe folder, and its files are counted but not listed one by one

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

### Requirement: The note never replaces a file
IceDepot SHALL create the note only as a new file. When a file, folder or link already exists at the chosen path, it SHALL say so and exit with a non-zero status before reading any file. When the path is taken during the run, or the note cannot be written, it SHALL write nothing there, say why, and exit with a non-zero status, while still printing the report.

#### Scenario: Path taken
- **WHEN** the user asks for the note at a path where a file already exists
- **THEN** that file is unchanged, no file is read, and the command exits with a non-zero status

#### Scenario: Path taken during the run
- **WHEN** another program creates a file at the note path while the archive runs
- **THEN** that file is unchanged, the report is still printed, and the command exits with a non-zero status

### Requirement: The note is kept outside the folder
IceDepot SHALL refuse a note path inside the folder the note describes, before reading any file, so the note is not deleted with the files it lists. Paths SHALL be compared after resolving links and `..`, and without regard to case on macOS and Windows.

#### Scenario: Note in the archived folder
- **WHEN** the user runs `icedepot archive trip --note trip/where.txt`
- **THEN** it exits with a non-zero status, says the note would be deleted with the files, and reads no file

### Requirement: The report only reads local files
Building the report SHALL only read file names, sizes and modified times. It SHALL NOT read file contents, delete, move, rename, trash or change any local file. The only local write SHALL be the new note file, when asked for.

#### Scenario: Report then check
- **WHEN** a report is built for a folder
- **THEN** every file in the folder is still there, with the same content and modified time

### Requirement: Archived in another bucket
A file whose only verified objects are in another bucket, or in no recorded bucket, SHALL be listed as not safe, archived in another bucket only, with the bucket names (or that the bucket was not recorded) and the advice to archive the folder again in the current bucket.

#### Scenario: Bucket changed
- **WHEN** `a.jpg` was archived and verified in the bucket `icedepot-123456789012-us-east-1`, is unchanged, and the current bucket is `icedepot-123456789012-eu-west-1`
- **THEN** the report lists `a.jpg` as not safe, archived only in `icedepot-123456789012-us-east-1`, and the folder is not safe to delete

#### Scenario: Bucket not recorded
- **WHEN** the only verified object for `a.jpg` has no bucket (from a catalog version 1 batch)
- **THEN** the report lists `a.jpg` as not safe and says its bucket was not recorded

### Requirement: Chosen files never make a folder safe
A report made from a scan of chosen files SHALL list the safe files one by one and SHALL NOT call their folder, or any folder, safe to delete.

#### Scenario: One file of a folder archived
- **WHEN** a folder holds `a.jpg` and `b.jpg` and the user archives only `a.jpg`
- **THEN** the report lists `a.jpg` as safe to delete and does not say that the folder is safe

### Requirement: Files left out by the user's rules
The report of an archive run SHALL list every file that the user's rules leave out as not safe, with the rule that matched, since the run did not read it. The report from the catalog alone (`icedepot report`) SHALL look such a file up like any other: safe when it was archived and its size and modified time did not change, otherwise not safe, left out by the rules.

#### Scenario: Archived before the rule was made
- **WHEN** `film.mov` was archived and is unchanged, the user then leaves out videos and runs `icedepot report`
- **THEN** it lists `film.mov` as safe to delete

#### Scenario: Changed with its size and date kept
- **WHEN** `vault.hc` was archived, its content changed with the same size and modified time, `*.hc` is left out, and the folder is archived again
- **THEN** the report of that run lists `vault.hc` as not safe, and its folder is not safe

#### Scenario: Edited after the rule was made
- **WHEN** `film.mov` was archived, videos are left out, and `film.mov` is edited
- **THEN** `icedepot report` lists it as not safe, left out by the rules
