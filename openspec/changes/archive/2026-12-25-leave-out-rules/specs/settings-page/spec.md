## ADDED Requirements

### Requirement: Choose the files to leave out
The page SHALL show the files the user leaves out of the archive (specs/leave-out-rules) in a form with the names, one on each line, the types, and the two sizes, and SHALL save them for the next runs, leaving the other settings as they are. Rules that make no sense SHALL be refused with the reason, with the form as the user filled it in, and nothing SHALL change.

#### Scenario: Leave out backups and videos
- **WHEN** the user writes `*.bak`, ticks Videos and saves
- **THEN** the page shows both rules, and the next review of a folder leaves these files out

#### Scenario: What is always left out
- **WHEN** the user opens the page
- **THEN** it names the built-in list of system and temporary files, and says that files left out stay on the computer and that the archive is not changed

#### Scenario: A size that is no size
- **WHEN** the user writes "big" as the size
- **THEN** the page says what a size looks like, still shows the names and types the user had filled in, and the saved rules are unchanged
