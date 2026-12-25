# folder-scan Specification

## Purpose

Defines the read-only scan of a folder the person chooses to archive: which files are listed, ignored or skipped, how cloud-only files and Google pointer files are handled, and how files are hashed and duplicates inside the folder found.

## Requirements

### Requirement: Read-only scan of a chosen folder
IceDepot SHALL list every file under a chosen folder with its path relative to that folder, its size and its modified time, without changing, moving or deleting anything. Relative paths SHALL use `/` as separator and be normalized to Unicode NFC. The list SHALL be in the same order on every run.

#### Scenario: Nested folders
- **WHEN** the user scans a folder that holds `a.jpg` and `trip/b.jpg`
- **THEN** the result lists `a.jpg` and `trip/b.jpg` with their sizes and modified times, and both files are unchanged

#### Scenario: Name in NFD form
- **WHEN** a file name is stored in decomposed Unicode (NFD), as macOS can do
- **THEN** its relative path in the result is in NFC form

#### Scenario: Name clash after normalization
- **WHEN** a folder holds two files whose names differ only in Unicode form (NFC and NFD)
- **THEN** the first is listed, and the second is listed as unreadable because another file has the same name in a different Unicode form

#### Scenario: Name that is not valid Unicode
- **WHEN** a file name is not valid Unicode
- **THEN** it is listed as unreadable with that reason, and the scan goes on

#### Scenario: Very deep folders
- **WHEN** folders are nested deeper than Python's recursion limit allows
- **THEN** the scan still lists every file

#### Scenario: Folder does not exist
- **WHEN** the chosen path does not exist or is not a folder
- **THEN** the scan fails with a message that names the path

### Requirement: Links are not followed
The scan SHALL NOT follow symbolic links or Windows junctions. Each one SHALL be listed as skipped.

#### Scenario: Link to another folder
- **WHEN** the folder holds a symbolic link to a folder outside it
- **THEN** no file from the other folder is listed, and the link is listed as skipped

### Requirement: Ignore rules
The scan SHALL skip files whose names match the ignore rules, case-insensitively, comparing the NFC form of names and patterns. The default rules are `.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini`, `~$*`, `.~lock.*#` and `*.tmp`. They SHALL always apply. Ignored files SHALL be counted and listed. The caller MAY give rules of the user on top (specs/leave-out-rules); the files these leave out SHALL be listed apart, each with the reason and its size.

#### Scenario: System files
- **WHEN** the folder holds `.DS_Store`, `._IMG_1.jpg` and `IMG_1.jpg`
- **THEN** only `IMG_1.jpg` is listed as a file to archive, and the other two are listed as ignored

#### Scenario: Extra pattern
- **WHEN** the caller leaves out the name `*.lrcat-wal`
- **THEN** files matching it are not listed as files to archive, and are listed as left out with that reason

### Requirement: Cloud-only files are flagged
The scan SHALL flag cloud-only files (placeholders of iCloud Drive, Google Drive for desktop, OneDrive and similar) without reading their content: on macOS by the dataless flag, on Windows by the recall-on-data-access, recall-on-open or offline attributes. The result SHALL give the number and total size of cloud-only files, which is how much reading them will download.

#### Scenario: Old iCloud placeholder
- **WHEN** the folder holds a hidden iCloud stub such as `.IMG_1.jpg.icloud` (macOS 13 and earlier)
- **THEN** it is skipped and listed with a note to download it in Finder first, because its real size is not known

#### Scenario: Placeholder file
- **WHEN** a file carries the macOS dataless flag or one of the Windows recall or offline attributes
- **THEN** it is listed as cloud-only and its size counts toward the size to download

### Requirement: Google pointer files are skipped
The scan SHALL skip Google pointer files (`.gdoc`, `.gsheet`, `.gslides`, `.gdraw`, `.gform`, `.gmap`, `.gsite`, `.gtable`, `.gjam`, `.gscript`, `.glink`) and list them, because they are links to online documents, not the documents. The listing SHALL say that Google documents must be exported first (Download in the Google editor, or Google Takeout).

#### Scenario: Google Doc link
- **WHEN** the folder holds `Budget.gsheet`
- **THEN** it is not listed as a file to archive, and it is listed as a skipped Google pointer file

### Requirement: Library bundles are not entered
The scan SHALL NOT enter library packages (`.photoslibrary`, `.photolibrary`, `.aplibrary`, `.migratedphotolibrary`, `.migratedaplibrary`). Each one SHALL be listed as skipped, with a note that photo libraries go through the Apple Photos import.

#### Scenario: Photos library inside the folder
- **WHEN** the folder holds `Photos Library.photoslibrary`
- **THEN** no file inside it is listed, and the library is listed as skipped

#### Scenario: Library chosen as the folder
- **WHEN** the chosen folder is a library bundle, or is inside one
- **THEN** the scan fails with a message that photo libraries go through the Apple Photos import

### Requirement: Unreadable entries do not stop the scan
A file or folder that cannot be read SHALL be listed with the reason, and the scan SHALL go on with the rest.

#### Scenario: Folder without permission
- **WHEN** a subfolder cannot be opened
- **THEN** it is listed as unreadable with the reason, and the files elsewhere are still listed

### Requirement: SHA-256 of each file
When asked to hash, IceDepot SHALL compute the SHA-256 of every listed file by reading it, opened for reading only. The size and modified time kept with each hash SHALL be the ones read when it was hashed, not the ones from the listing. If a file's size or modified time changes while it is read, it SHALL be reported as changed while reading and get no hash.

#### Scenario: Hash
- **WHEN** a file holds the bytes `abc`
- **THEN** its SHA-256 is `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad`

#### Scenario: File edited between scan and hash
- **WHEN** a file is edited after the listing and before it is hashed
- **THEN** its hash comes with the new size and modified time

#### Scenario: File changes during hashing
- **WHEN** a file's size or modified time differs after it was read
- **THEN** it is reported as changed while reading and has no hash

### Requirement: Files that cannot be hashed
A file that cannot be read, or is no longer a regular file (for example replaced by a link after the listing), SHALL be reported with the reason and SHALL NOT be read. Hashing SHALL go on with the other files.

#### Scenario: File replaced by a link
- **WHEN** a listed file is replaced by a link before it is hashed
- **THEN** it is reported as no longer a regular file, and nothing is read through the link

### Requirement: Free space check before reading cloud-only files
Before hashing, if any listed file is cloud-only, IceDepot SHALL check that the free space on the folder's disk is at least the total size of the cloud-only files plus 1 GB. If not, hashing SHALL stop before reading any file, with a message that gives the space needed and the space free.

#### Scenario: Not enough space
- **WHEN** the cloud-only files total 50 GB and the disk has 20 GB free
- **THEN** no file is read, and the message gives both sizes

### Requirement: Duplicates inside the folder
After hashing, non-empty files with the same SHA-256 SHALL be grouped and reported as duplicates inside the folder. Empty files SHALL NOT be reported as duplicates.

#### Scenario: Same photo twice
- **WHEN** `a.jpg` and `copy/a.jpg` have the same content
- **THEN** they are reported together as one group of duplicates

#### Scenario: Empty files
- **WHEN** the folder holds several empty files
- **THEN** they are not reported as duplicates

### Requirement: Long paths on Windows
On Windows, IceDepot SHALL list, read and check files whose full path is 248 characters or more, by opening them with the `\\?\` prefix (`\\?\UNC\` for network paths), whatever the system's long path setting. Paths shown to the user and kept in the catalog SHALL have no prefix.

#### Scenario: Deep folder
- **WHEN** a folder on Windows holds a file whose full path is longer than 260 characters
- **THEN** the scan lists it under its plain path, and hashing reads it

#### Scenario: Short paths and other systems
- **WHEN** a path is shorter than 248 characters, relative, already prefixed, or on macOS or Linux
- **THEN** it is used as it is

### Requirement: Files in use on Windows
When Windows refuses to read a file because another program holds it (a sharing or lock violation), hashing SHALL try again up to 3 times in all, 2 seconds apart. If the file is still in use, it SHALL be reported as in use by another program, with the advice to close that program and archive the folder again, and hashing SHALL go on with the other files. Other read errors SHALL NOT be tried again.

#### Scenario: Busy for a moment
- **WHEN** a file is in use on the first try and free on the second
- **THEN** it is hashed after one wait of 2 seconds

#### Scenario: Kept open
- **WHEN** a file stays in use on all 3 tries
- **THEN** it is reported as in use by another program, and the other files are hashed

#### Scenario: Permission denied
- **WHEN** a file cannot be read for another reason
- **THEN** it is reported with that reason at once, with no wait

### Requirement: Scan of chosen files
IceDepot SHALL be able to scan chosen files that share one folder. Only those files SHALL be listed, by the same rules as in a scan of their folder, with their name as the path in the folder. Files of different folders, a mix of folders and files, and a path that is not a file SHALL be refused. A chosen file that is gone when the scan runs SHALL be listed as one that could not be read.

#### Scenario: Two of three files
- **WHEN** a folder holds `a.jpg`, `b.jpg` and `c.jpg` and the user chooses `a.jpg` and `c.jpg`
- **THEN** the scan lists only `a.jpg` and `c.jpg`

#### Scenario: Files in different folders
- **WHEN** the user chooses `2019/a.jpg` and `2020/b.jpg`
- **THEN** IceDepot refuses and says to archive one folder at a time

### Requirement: Cloud-only files read at the same time
Hashing SHALL read up to 8 cloud-only files at the same time, and the other files one at a time beside them. The free space check SHALL come before the first read and count every cloud-only file. A cloud-only file that cannot be read SHALL be tried once more after the others, alone, before it is reported; once 3 of these second tries in a row have failed, the rest SHALL be reported without one. The result SHALL be in the order of the scan, whichever file was read first.

#### Scenario: Many small online-only photos
- **WHEN** a folder holds 100 cloud-only photos
- **THEN** up to 8 of them are downloaded at the same time, and the result is the same as when they are read one by one

#### Scenario: Download refused
- **WHEN** the download of a file fails while others run, and works when tried again
- **THEN** the file is hashed and not reported

### Requirement: Hashing can be stopped
When hashing is stopped or fails, no other file SHALL be read, and it SHALL end within a few seconds, even when a download hangs or every file fails.

#### Scenario: Stop during the downloads
- **WHEN** the user stops the review while files are being downloaded
- **THEN** the review ends within a few seconds, and no other file is read

### Requirement: Dates that cannot be saved
A file whose modified time does not fit in 64 bits of nanoseconds (before 1677 or after 2262) SHALL be listed as one that cannot be read, with the reason, and the scan SHALL go on with the rest.

#### Scenario: A damaged date on a network drive
- **WHEN** one file of a folder has a modified time in the year 2500
- **THEN** it is listed with "its modified time is not a real date", and the other files are planned

### Requirement: Paths the system refuses
When the system refuses to say what a chosen path is (no permission, a name that is too long, a network share that went away), IceDepot SHALL refuse the path with the reason, on the page and in the terminal, and read nothing.

#### Scenario: A folder inside one without permission
- **WHEN** the user types the path of a folder inside another one they may not read
- **THEN** the form is shown again with the path and "cannot be read"
