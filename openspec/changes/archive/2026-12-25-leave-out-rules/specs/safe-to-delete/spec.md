## ADDED Requirements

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
