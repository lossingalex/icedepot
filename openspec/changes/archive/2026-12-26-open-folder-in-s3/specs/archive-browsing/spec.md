# archive-browsing Specification Delta

## ADDED Requirements

### Requirement: Open a folder in S3
The page of a folder with files SHALL have "Open in S3". When all its files are in the S3 folder of the same name, and that S3 folder holds no other archived file, it SHALL be a link that opens this S3 folder in the AWS console, in a new tab. A folder with no file SHALL NOT have it. IceDepot SHALL work it out from the catalog, without a request to AWS. The link and the help of the page SHALL say what to do when the console refuses: update the AWS setup, or switch to the role IceDepotUser.

#### Scenario: Folder as it was archived
- **WHEN** the user presses "Open in S3" on `trips/Samui`, whose files were never moved
- **THEN** a new tab opens the AWS console at `data/trips/Samui/` in the bucket

#### Scenario: Empty folder
- **WHEN** the user made the folder `Family` and no file is in it
- **THEN** its page has no "Open in S3"

### Requirement: Folder that is elsewhere in S3
In every other case "Open in S3" SHALL open a list that says how S3 differs, with a link to each S3 folder that holds files of this folder, the number of these files, and how many archived files that S3 folder holds when it holds more. Of more than 10 S3 folders it SHALL show the 10 with the most files and the number of the others. It SHALL work without JavaScript.

#### Scenario: Moved folder
- **WHEN** `trips/Samui` was moved to `Family/Samui`, and the user presses "Open in S3" there
- **THEN** a list says that S3 has these files in another folder, with one link, to `data/trips/Samui/`

#### Scenario: Files from two folders
- **WHEN** `Best of` holds 2 files archived in `trips` and 1 archived in `phone`
- **THEN** the list has a link to `data/trips/` and one to `data/phone/`, with the number of files of each

#### Scenario: Files moved out
- **WHEN** 2 of the 5 files archived in `phone` were moved to `Family`, and the user presses "Open in S3" on `phone`
- **THEN** the list has a link to `data/phone/` and says that 3 of its 5 files are shown here
