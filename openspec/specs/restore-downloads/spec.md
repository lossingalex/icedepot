# restore-downloads Specification

## Purpose

Bring restored files back onto the computer: download each ready file of a requested basket into a chosen folder, check its SHA-256 against the archive, never replace or remove a local file, resume a download that stopped, and keep restores and downloads within the free internet transfer of each month when the user asks.

## Requirements

### Requirement: Download restored files
For a requested basket, IceDepot SHALL download each file whose restored copy is ready into the folder the user chooses, at `<folder>/<collection>/<path in the collection>`, and SHALL compare the SHA-256 computed while it arrives with the basket item's. Files whose copy is not ready or has expired SHALL NOT be downloaded and SHALL be counted in the result.

#### Scenario: Two ready files
- **WHEN** the user downloads a basket whose 2 files are restored, into an empty folder
- **THEN** both files are written under `<folder>/<collection>/`, their SHA-256 matches, and both are recorded as verified

#### Scenario: Copy not ready
- **WHEN** a basket has 1 ready file and 1 file still being restored
- **THEN** only the ready file is downloaded and the result counts 1 file not ready yet

### Requirement: Download records
Each file's download SHALL be recorded in `restores.sqlite` with its local path and its state: downloading, verified, damaged (the SHA-256 differs) or failed (with the reason). A damaged file SHALL be named in the result and SHALL NOT be removed.

#### Scenario: Checksum differs
- **WHEN** the bytes received do not have the item's SHA-256
- **THEN** the file is recorded as damaged with its path, the result names it, and the file is not removed

### Requirement: Never overwrite a local file
A download SHALL create a file only where no file exists, with an exclusive create, and SHALL NOT delete, move, rename, replace or truncate a local file. The only change to an existing file SHALL be appending to a download that IceDepot recorded as its own and unfinished.

#### Scenario: File created while downloading
- **WHEN** another program creates a file at the target just before IceDepot opens it
- **THEN** IceDepot does not write into that file and uses the next free name

### Requirement: File already at the target
When a file already exists at the target and has the item's size and SHA-256, the item SHALL be recorded as verified without downloading it. Otherwise the download SHALL go to the next free name in the same folder: `name (restored).ext`, then `name (restored 2).ext`, and so on.

#### Scenario: Same file already there
- **WHEN** the target already holds a file with the item's SHA-256
- **THEN** nothing is downloaded and the item is recorded as verified at that path

#### Scenario: Another file with the same name
- **WHEN** the target holds a different file
- **THEN** that file is left as it is and the download goes to `name (restored).ext`

#### Scenario: Damaged copy downloaded again
- **WHEN** a basket with a damaged download is downloaded again
- **THEN** the damaged file stays and a new copy goes to a new name

### Requirement: Resume an unfinished download
When a file is recorded as downloading, its file is still the file that download wrote, and it is not larger than the item, a new download of the basket SHALL resume it: it SHALL hash the bytes already there and ask S3 only for the rest (a `Range` request), appending to the same file. When the file is gone, the download SHALL start again at the same path.

#### Scenario: Stopped half way
- **WHEN** a download stopped after half of a file and the basket is downloaded again
- **THEN** only the second half is requested from S3 and the file is recorded as verified

### Requirement: Safe download paths
A basket item whose collection or path has a part that is empty, `.` or `..`, or contains a NUL, or (outside Windows) a backslash, SHALL NOT be downloaded; it SHALL be recorded as failed with the reason. On Windows, a backslash is one of the characters replaced by the Windows name rules. No download SHALL write outside the chosen folder.

#### Scenario: Path that climbs out
- **WHEN** an item's path is `../outside.jpg`
- **THEN** nothing is written and the item is recorded as failed with an unsafe path

#### Scenario: Backslash
- **WHEN** an item's path is `a\..\b.jpg`
- **THEN** it is refused on macOS and Linux, and restored as `a_.._b.jpg` on Windows

### Requirement: Free disk space before a download
Before downloading, IceDepot SHALL check that the disk of the chosen folder has room for the bytes left to download, and SHALL stop with a message giving both sizes when it has not.

#### Scenario: Disk too small
- **WHEN** 5 GB are left to download and the disk has 1 GB free
- **THEN** nothing is downloaded and the message gives both sizes

### Requirement: Free download allowance count
IceDepot SHALL count the bytes it receives from S3 for downloads on this computer for each calendar month (UTC). The free allowance left SHALL be the free internet transfer per month from the price file (100 GB, as 10^9 bytes per GB) minus this month's count, never below zero. Wherever the allowance left is shown, IceDepot SHALL say that it counts only IceDepot's downloads on this computer. Restore estimates SHALL use the allowance left.

#### Scenario: After a 30 GB download
- **WHEN** IceDepot downloaded 30 GB this month
- **THEN** the allowance left is 70 GB and the next estimate charges transfer only above 70 GB

### Requirement: Free-download mode for downloads
With free-download mode, a download SHALL take the ready files in basket order while their total stays within the allowance left, and SHALL report the other files as waiting for next month's allowance, with the date the next month starts.

#### Scenario: Allowance smaller than the basket
- **WHEN** 2 GB are left and a basket has three ready files of 1 GB each
- **THEN** two files are downloaded and one is reported as waiting for next month

### Requirement: Free-download mode for requests
With free-download mode, a request of the open basket SHALL request only its files, in basket order, whose total fits in the allowance left minus the size of files requested this month and not downloaded yet. The other files SHALL move to a new open basket of the same bucket, and the basket file SHALL list only the files requested. A basket requested before SHALL be requested again as it is.

#### Scenario: Split across months
- **WHEN** 2 GB are left and the open basket has three files of 1 GB each, requested with free-download mode
- **THEN** two files are requested, the basket file lists those two, and the third is in a new open basket

### Requirement: Nothing fits the free allowance
When free-download mode leaves no file to request, nothing SHALL be requested and the message SHALL give the allowance left and the date the next month starts. A file larger than the whole monthly allowance SHALL be named with a hint to request it without free-download mode.

#### Scenario: Nothing fits
- **WHEN** no allowance is left this month
- **THEN** nothing is requested, the basket is unchanged, and the message gives the date the next month starts

### Requirement: Download command
`icedepot restore download [ID]` SHALL check a requested basket's status with S3 (the most recent requested basket when no ID is given) and download it into `--to FOLDER` (default: a folder named after the basket in the user's Downloads folder), with `--free-only` for free-download mode. It SHALL print the counts and the path of each damaged or failed file, and exit with an error code when any file is damaged or failed.

#### Scenario: Download from the command line
- **WHEN** the user runs `icedepot restore download --to FOLDER` for a ready basket
- **THEN** the files are in FOLDER, verified, and the command prints the counts and exits with 0

### Requirement: Free-download options on the command line
`icedepot restore request` SHALL accept `--free-only`, and `icedepot restore show` SHALL show the allowance left.

#### Scenario: Request with free-download mode
- **WHEN** the user runs `icedepot restore request --free-only --yes`
- **THEN** only the files that fit in the allowance left are requested

### Requirement: Download from the basket page
The page of a requested basket SHALL have a download form with the folder and a free-download mode box. Sending it SHALL check the basket's status with S3 and start the download in the background, and only one download SHALL run at a time. While it runs the page SHALL show the files and bytes done and keep them up to date: with JavaScript only that part changes, without it the page reloads itself. Every form SHALL carry the CSRF token.

#### Scenario: Download from the page
- **WHEN** the user sends the download form of a ready basket with a folder
- **THEN** the files are downloaded and verified, and the basket page shows them as downloaded with their paths

#### Scenario: Form without token
- **WHEN** the download form is sent without the CSRF token
- **THEN** it is refused and nothing is downloaded

### Requirement: Download folder on the page
The download form SHALL accept only a full path inside the user's home folder or on another drive (an external disk on macOS and Linux, a drive other than the system drive on Windows), checked after resolving links and `..`. Any other folder SHALL be refused with a message that points to `icedepot restore download --to`.

#### Scenario: Folder outside the home folder
- **WHEN** the user sends the download form with a folder outside the home folder and outside any other drive
- **THEN** the page refuses it, points to `icedepot restore download --to`, and nothing is downloaded

### Requirement: Download states on the pages
The basket page SHALL show each file's download state and local path. The request form of the Restore page SHALL have the free-download mode box, and the Restore page SHALL show the allowance left and how much of it the basket takes.

#### Scenario: Allowance on the Restore page
- **WHEN** IceDepot downloaded 30 GB this month
- **THEN** the Restore page shows 70 GB left, counting only IceDepot's downloads on this computer

### Requirement: A resume never appends to another file
When a download starts, IceDepot SHALL record which file it writes (its device and file number). When another file is at the recorded path, or no file was recorded (a download from before this record), a new download SHALL NOT touch that file and SHALL start again under a free name.

#### Scenario: Another file put at the same path
- **WHEN** a download stopped half way, its partial file was deleted, and another smaller file was put at the same path before the basket is downloaded again
- **THEN** that file is left as it is and the download goes to `name (restored).ext`

### Requirement: Windows names at restore
On Windows, each folder and file name of a restored item SHALL be made valid for Windows: each of `< > : " / \ | ? *` and each control character SHALL become `_`; trailing dots and spaces SHALL become `_`; a device name (`CON`, `PRN`, `AUX`, `NUL`, `COM0` to `COM9`, `LPT0` to `LPT9`, `CONIN$`, `CONOUT$`), with or without an extension, SHALL get `_` after its base. The key in the archive SHALL keep the original name, and other systems SHALL keep names as they are.

#### Scenario: Name with a colon
- **WHEN** `notes: june.txt` is restored on Windows
- **THEN** it is written as `notes_ june.txt`, verified, and listed as renamed

#### Scenario: Device name
- **WHEN** `CON.jpg` is restored on Windows
- **THEN** it is written as `CON_.jpg`

#### Scenario: Same name on macOS
- **WHEN** `who?.jpg` is restored on macOS
- **THEN** it keeps its name and is not listed as renamed

### Requirement: Renamed files are listed
Files restored under a new name SHALL be listed after the download, in the terminal and on the basket page, with the key and the local path.

#### Scenario: List after a download
- **WHEN** a download on Windows renames one file
- **THEN** the result says one file got a new name and shows its key and local path

### Requirement: Long paths at restore on Windows
On Windows, a download SHALL create folders and write files whose full path is 248 characters or more through the `\\?\` prefix. Download records and the result SHALL keep the plain path.

#### Scenario: Deep restore
- **WHEN** a restored file's path in the chosen folder is longer than 260 characters on Windows
- **THEN** it is written and verified, and its record holds the plain path

### Requirement: Show the downloaded files
On macOS and Windows the page of a request with downloaded files SHALL offer a button that shows them in the Finder or in File Explorer. The folder SHALL come from the download records, never from the browser. When it cannot be shown, the page SHALL say so. On other systems there SHALL be no such button and its route SHALL answer 404.

#### Scenario: Show in Finder
- **WHEN** the user on macOS presses the button after a download
- **THEN** the Finder shows the folder that holds the files
