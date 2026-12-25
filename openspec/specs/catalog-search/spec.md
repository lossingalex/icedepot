# catalog-search Specification

## Purpose

Find archived files fast, by words in their names and paths and by filters (type, date, size, camera, collection, status), from the local catalog alone: no restore, no AWS call. Used by `icedepot search` and by the local web server for the browse pages.

## Requirements

### Requirement: Search by words
IceDepot SHALL search the files of one bucket in the catalog by the words typed. Every word SHALL match the start of a word in the file's paths (where it is shown, where it was archived from, and its aliases), capture date, type, place, or camera and lens, in any order and whatever the case and accents. Characters such as `_`, `-`, `.` and `/` SHALL separate words. Typed text SHALL never be read as search syntax. No words SHALL match every file.

#### Scenario: Words in any order
- **WHEN** the catalog holds `data/photos/Samui 2019/IMG_0042.mp4` and the user searches `mp4 samui`
- **THEN** that file is found

#### Scenario: Start of a word, accents ignored
- **WHEN** the catalog holds `data/photos/Été/plage.jpg` and the user searches `ete pla`
- **THEN** that file is found

#### Scenario: Search syntax typed
- **WHEN** the user searches `"beach" OR NEAR(`
- **THEN** the search runs without error and finds only files matching those words

#### Scenario: Other bucket
- **WHEN** a file is archived in another bucket only
- **THEN** a search in the current bucket does not find it

#### Scenario: Moved file
- **WHEN** `trips/Samui/a.jpg` was moved to `Family/2019/a.jpg`
- **THEN** a search for `family` finds it, and so does a search for `samui`

### Requirement: Filters
A search SHALL accept these filters, all optional and combined with each other and with the words: type (`photo`, `video`, `other`, one or more), date range (first and last day, inclusive), size range (smallest and largest, inclusive), camera (part of the camera name, any case), folder (its path, with the folders below it), and status (`verified`, `uploading`, `missing`; `verified` when not given).

#### Scenario: Photos of one year
- **WHEN** the user searches with the type `photo` and the dates 2019-01-01 to 2019-12-31
- **THEN** only photos captured in 2019 are found

#### Scenario: Large videos
- **WHEN** the user searches with the type `video` and a smallest size of 100 MB
- **THEN** only videos of 100 MB or more are found

#### Scenario: Not verified
- **WHEN** a file was uploaded but not verified
- **THEN** a search without a status filter does not find it, and a search with the status `uploading` does

#### Scenario: Wrong filter value
- **WHEN** a search asks for the type `song` or a last day before its first day
- **THEN** it fails with a message that names the wrong value, and nothing is searched

### Requirement: Date and type of a file
For search, the date of a file SHALL be its capture date, or the day it was last modified (local time) when it has no media record. The type of a file with no media record SHALL come from its extension, as for thumbnails.

#### Scenario: Document
- **WHEN** `notes.pdf` was archived (no media record) and last modified on 2020-03-04
- **THEN** it is found with the type `other` and the dates 2020-03-01 to 2020-03-31

### Requirement: Search results
Results SHALL be sorted newest first unless another order is asked: `newest`, `oldest`, `path`, `largest`, `smallest`, or `best` (best match first, for a search with words). A search SHALL return at most the number of files asked for (100 when not given, never more than 1,000), starting at an offset, with the total number of files that match. Each file SHALL come with its key, collection, path, size, type, date, camera, place, status and the key of its small thumbnail when it has one.

#### Scenario: Paging
- **WHEN** 250 files match and the user asks for 100 files from offset 200
- **THEN** 50 files are returned and the total is 250

### Requirement: Find any file in under a second
Opening a catalog of 100,000 archived files and running a search by words, a search by filters only, and a search with both SHALL each take under one second on the CI computers.

#### Scenario: Large catalog
- **WHEN** a catalog file holds 100,000 archived files with media records and aliases
- **THEN** each of those searches, including opening the catalog, returns in under one second

### Requirement: Search command
`icedepot search [WORDS]...` SHALL print the files found, one per line with date, type, size and path, after a line with the total, the bucket searched, and how many are shown. It SHALL read the local catalog only, with no AWS call and no sign-in, and search the last bucket archived to on this computer unless `--bucket` is given.

#### Scenario: Search from the terminal
- **WHEN** the user runs `icedepot search samui --type video`
- **THEN** it names the bucket searched, the number of files found, and lists the videos whose paths hold a word starting with `samui`

#### Scenario: Nothing archived yet
- **WHEN** the user runs `icedepot search beach` and no bucket is known on this computer
- **THEN** it says that nothing was archived from this computer yet, and exits without error

#### Scenario: Wrong size
- **WHEN** the user runs `icedepot search --min-size big`
- **THEN** it fails with a message about the size and searches nothing

### Requirement: Search command options
`icedepot search` SHALL take the filters as options (`--type`, `--from`, `--to`, `--min-size`, `--max-size`, `--camera`, `--folder`, `--status`), and `--sort`, `--limit`, `--offset`, `--bucket` and `--json` (the results as JSON). Sizes SHALL accept a number of bytes or units such as `500KB`, `10MB` or `1.5GB` (1 KB = 1,000 bytes).

#### Scenario: JSON output
- **WHEN** the user runs `icedepot search beach --json`
- **THEN** it prints JSON with the bucket, the total and the files found, and nothing else

### Requirement: Search endpoint
The local web server SHALL answer `GET /api/search` with the search results as JSON: the bucket searched, the total, and the files found. It SHALL take the words as `q` and the filters, sort and paging as query parameters named like the command's options. A wrong value SHALL get status 400 with a message. It SHALL only read the catalog, and SHALL be protected like every other route of the server.

#### Scenario: Search from the page
- **WHEN** the page asks `/api/search?q=samui&type=video`
- **THEN** the answer is JSON with the bucket, the total and the matching videos

#### Scenario: No launch token
- **WHEN** a browser without the session cookie asks `/api/search`
- **THEN** it gets no results

### Requirement: Spread over types and months
For any search the core SHALL give the number of files of each type, leaving out the search's own type filter, the number of files found in each month, newest first, and the size of all files found. A search SHALL also take a list of object keys to look in.

#### Scenario: Type chosen
- **WHEN** a search finds 2 photos and 1 video and the type is set to video
- **THEN** the types still count 2 photos and 1 video, and the months count only the video
