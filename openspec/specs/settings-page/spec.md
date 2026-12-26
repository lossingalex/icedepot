# settings-page Specification

## Purpose

Defines the Settings page: what this computer keeps to itself and the user can change: the room the saved previews may take, and the files to leave out of the archive. It also shows one choice that is kept in AWS: how long a sign-in can delete.

## Requirements

### Requirement: Settings page
The page `/settings` SHALL show how much room the saved previews take on this computer, their limit and their folder, and SHALL say that the oldest ones go first, that they are downloaded again when needed, and that files and the archive are not touched. It SHALL need no answer from AWS.

#### Scenario: Look at the settings
- **WHEN** the user opens the Settings page without an internet connection
- **THEN** it shows, for example, "1.2 GB of 5 GB used"

### Requirement: Choose the limit
The page SHALL let the user choose the limit in whole GB, from 1 to 1,000. Saving SHALL keep it for the next runs, leave the other settings as they are, and start making room at once when the saved previews take more. When that takes more than a few seconds, the page SHALL answer and say that it goes on. A value outside the range SHALL be refused with the range, and nothing SHALL change. When the settings file cannot be read or written, the page SHALL say so.

#### Scenario: A smaller limit
- **WHEN** the saved previews take 4 GB and the user saves a limit of 2 GB
- **THEN** the oldest copies are removed and the page shows at most 2 GB used

#### Scenario: Very many pictures to remove
- **WHEN** a much smaller limit is saved and removing the copies takes a minute
- **THEN** the page answers after a few seconds, says that older pictures are still being removed, and the program can be stopped meanwhile

#### Scenario: Not a possible limit
- **WHEN** the user sends 0 or a text as the limit
- **THEN** the page says to choose from 1 to 1,000 GB, and the limit is unchanged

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

### Requirement: Two changes at the same moment
When two settings are saved at the same moment, both SHALL be kept.

#### Scenario: Two tabs
- **WHEN** the limit on the previews is saved in one tab while the files to leave out are saved in another
- **THEN** both are in the settings

### Requirement: Your phone over Wi-Fi
The page SHALL have a switch for the access over Wi-Fi (specs/phone-access) and its password in plain text, filled in with a proposed one. While the access is on it SHALL show the address to open on the phone, the password, the devices that signed in and the wrong passwords counted, and every page SHALL show in the menu that it is on.

#### Scenario: Turn it on
- **WHEN** the user turns the access on
- **THEN** the page shows an address such as `http://192.168.1.20:4233` and the password to type on the phone

#### Scenario: A password that is too short
- **WHEN** the user turns it on with the password "abc"
- **THEN** the page says that 8 to 64 characters are needed, and the access stays off

### Requirement: Signing in to delete
The page SHALL have a part to see and change how long a sign-in can delete (specs/delete-sign-in). The page itself SHALL still open without an answer from AWS: this part SHALL be loaded after it, and without JavaScript the page SHALL link to it.

#### Scenario: No connection
- **WHEN** the user opens the Settings page without an internet connection
- **THEN** the other settings can be used, and this part says that AWS cannot be reached
