## ADDED Requirements

### Requirement: Files left out by the user's rules
The report SHALL look up a file that the user's rules leave out like any other file. It SHALL list it as safe only when it was archived and did not change since; otherwise it SHALL list it as not safe, left out by the rules, with the rule that matched.

#### Scenario: Archived before the rule was made
- **WHEN** `film.mov` was archived and is unchanged, and the user then leaves out videos
- **THEN** the report lists `film.mov` as safe to delete

#### Scenario: Edited after the rule was made
- **WHEN** `film.mov` was archived, videos are left out, and `film.mov` is edited
- **THEN** the report lists it as not safe, left out by the rules

## MODIFIED Requirements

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
