## MODIFIED Requirements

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
