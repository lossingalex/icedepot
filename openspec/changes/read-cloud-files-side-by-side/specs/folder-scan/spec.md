## ADDED Requirements

### Requirement: Cloud-only files read at the same time
Hashing SHALL read up to 8 cloud-only files at the same time, and the other files one at a time beside them. The free space check SHALL come before the first read and count every cloud-only file. A cloud-only file that cannot be read SHALL be tried once more after the others, alone, before it is reported. The result SHALL be in the order of the scan, whichever file was read first. When hashing is stopped or fails, no file SHALL be read any further.

#### Scenario: Many small online-only photos
- **WHEN** a folder holds 100 cloud-only photos
- **THEN** up to 8 of them are downloaded at the same time, and the result is the same as when they are read one by one

#### Scenario: Download refused
- **WHEN** the download of a file fails while others run, and works when tried again
- **THEN** the file is hashed and not reported

#### Scenario: Stop during the downloads
- **WHEN** the user stops the review while files are being downloaded
- **THEN** the review ends once the reads under way have ended, and no other file is read
