# leave-out-rules Specification

## Purpose

Defines the files a user wants to leave out of the archive: the rules by name, type and size, when they count, and what is said about the files they leave out.

## Requirements

### Requirement: Rules by name, type and size
IceDepot SHALL let the user leave files out by name (`*` for any text and `?` for one character, every other character for itself, without regard to case and in NFC form), by type, and by size (smaller than or larger than a given size). A file SHALL be left out when any rule matches.

#### Scenario: By name
- **WHEN** the user leaves out `*.bak` and a folder holds `Notes.BAK` and `notes.txt`
- **THEN** `Notes.BAK` is left out and `notes.txt` is archived

#### Scenario: Name with brackets
- **WHEN** the user leaves out `photo [1].jpg` and a folder holds `photo [1].jpg` and `photo 1.jpg`
- **THEN** only `photo [1].jpg` is left out

#### Scenario: By type
- **WHEN** the user leaves out videos and a folder holds `a.jpg` and `a.mov`
- **THEN** only `a.jpg` is archived

#### Scenario: By size
- **WHEN** the user leaves out files larger than 4 GB
- **THEN** a file of exactly 4,000,000,000 bytes is archived and one of 4,000,000,001 bytes is left out

### Requirement: Type of a file
The type SHALL come from the end of the file's name, without opening the file: photos (RAW files included), videos, music and sound, PDFs, documents, spreadsheets, presentations, text files, compressed files, and every other type.

#### Scenario: Ending that IceDepot does not know
- **WHEN** the user leaves out "every other type" and a folder holds `vault.hc`
- **THEN** `vault.hc` is left out

### Requirement: Rules that make no sense are refused
IceDepot SHALL refuse, with the reason and without changing anything: a name with a slash or a control character, a name that matches every file, several names written as one, more than 200 names, an unknown type, all types at once, a size that is not a number with an optional unit or is not above zero, and a "smaller than" size above the "larger than" size.

#### Scenario: Everything left out
- **WHEN** the user leaves out the name `*`
- **THEN** it is refused with the reason, and the rules are as before

### Requirement: Where the rules count
The rules SHALL count whenever a folder is scanned, archived (chunked or not), reviewed on the archive page or reported on. They SHALL NOT count for files the user chooses one by one, nor for the Apple Photos import. They SHALL NOT remove anything from the archive.

#### Scenario: A file chosen by hand
- **WHEN** the user leaves out videos and archives the single file `a.mov`
- **THEN** `a.mov` is archived

#### Scenario: Live Photos of an import
- **WHEN** the user leaves out videos and files smaller than 10 KB, and imports a Live Photo from Apple Photos
- **THEN** its still, its video and its sidecar are all archived

### Requirement: Files left out are said and never read
IceDepot SHALL list the files the rules leave out apart from those of the built-in list, each with the rule that matched, and SHALL say how many they are and their total size. It SHALL NOT read them, so a cloud-only file among them is not downloaded and needs no free space.

#### Scenario: Large online-only video
- **WHEN** a folder holds an online-only video of 8 GB and files larger than 4 GB are left out
- **THEN** the review lists it as "larger than 4 GB", and it is not downloaded

### Requirement: Rules that cannot be read
When the settings file cannot be read, scanning, archiving, reviewing and reporting on a folder SHALL stop with the reason before any file is read or uploaded.

#### Scenario: Damaged settings file
- **WHEN** `config.toml` is damaged and the user archives a folder
- **THEN** IceDepot says so and uploads nothing
