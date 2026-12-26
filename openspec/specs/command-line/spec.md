# command-line Specification

## Purpose

Defines the `icedepot` command: how a user starts IceDepot from a terminal, which options it takes, and what it prints and returns.

## Requirements

### Requirement: Start with one command
Running `icedepot` with no subcommand SHALL do the same as `icedepot serve`: start the local server, print the launch URL, and open it in the default browser.

#### Scenario: Plain start
- **WHEN** the user runs `icedepot`
- **THEN** the server starts on loopback only, the launch URL is printed, and the default browser opens it

### Requirement: Serve options
`icedepot serve` SHALL accept `--no-browser`, which prints the launch URL without opening a browser, and `--port <number>`, which listens on that port instead of 4233 (0 picks a random free one). It SHALL refuse to listen on any address other than loopback.

#### Scenario: No browser
- **WHEN** the user runs `icedepot serve --no-browser`
- **THEN** the launch URL is printed and no browser is opened

#### Scenario: Port in use
- **WHEN** the user runs `icedepot serve --port <number>` and that port is taken
- **THEN** the command exits with a non-zero status and a message that names the port

### Requirement: Version
`icedepot --version` SHALL print `icedepot <version>`, where the version is the installed package version, and exit with status 0.

#### Scenario: Version output
- **WHEN** the user runs `icedepot --version`
- **THEN** it prints `icedepot 0.1.0a1` (the current version) and exits with status 0

### Requirement: Help
`icedepot --help` SHALL list the available commands with a one-line description each.

#### Scenario: Help output
- **WHEN** the user runs `icedepot --help`
- **THEN** the output lists `serve` with its description

### Requirement: Setup command
`icedepot setup aws` SHALL save the bundled setup template to a file and print the console steps to deploy it, as the `aws-setup-stack` capability describes.

#### Scenario: Help lists setup
- **WHEN** the user runs `icedepot --help`
- **THEN** the output lists `setup` and `status` with their descriptions

### Requirement: Status command
`icedepot status` SHALL print how much is archived when the local catalog lists files, who is signed in and the bucket health results, and exit with status 0 when no check reports Problem and 1 otherwise.

#### Scenario: Not signed in
- **WHEN** no AWS session is found
- **THEN** `icedepot status` says so, prints the sign-in steps and exits with status 1

#### Scenario: Archive on this computer
- **WHEN** the local catalog lists 74 files and the user runs `icedepot status` without a sign-in
- **THEN** it first prints the 74 files, their size and what they cost a month

### Requirement: Scan command
`icedepot scan FOLDER` SHALL scan the folder read-only and print the number and total size of files to archive, then the ignored, left out (with the rule), skipped (links, Google pointer files, library bundles), cloud-only and unreadable entries. `--ignore PATTERN` (repeatable) SHALL leave out more names, on top of the rules in the settings. The command SHALL make no AWS call. Without `--hash`, it SHALL NOT read file contents, so cloud-only files are not downloaded.

#### Scenario: List only
- **WHEN** the user runs `icedepot scan ~/Pictures/2019`
- **THEN** it prints the file count and total size, and no file content is read

#### Scenario: Missing folder
- **WHEN** the user runs `icedepot scan` on a path that does not exist
- **THEN** it exits with a non-zero status and a message that names the path

### Requirement: Scan with hashing
`icedepot scan FOLDER --hash` SHALL also hash the files and print the files changed while reading, the files that could not be read, and the groups of duplicates. It SHALL exit with a non-zero status, before reading any file, when there is not enough free space to read the cloud-only files.

#### Scenario: Hash and duplicates
- **WHEN** the user runs `icedepot scan FOLDER --hash` on a folder with two identical files
- **THEN** it prints that group of duplicates and exits with status 0

#### Scenario: Not enough space
- **WHEN** the cloud-only files do not fit in the free space
- **THEN** it exits with a non-zero status and prints the space needed and free

### Requirement: Archive dry run
`icedepot archive FOLDER --dry-run` SHALL scan and hash the folder as `scan --hash` does, build the archive plan against the catalog, and print the plan's totals, the renamed files with their new keys and the files whose keys are too long. It SHALL end with a line saying nothing was uploaded or changed. It SHALL make no AWS call and SHALL NOT create or change the catalog.

#### Scenario: First dry run
- **WHEN** the user runs `icedepot archive ~/Pictures/2019 --dry-run` with no catalog yet
- **THEN** it prints the number and size of files to upload, says nothing was uploaded or changed, exits with status 0, and no catalog file is created

#### Scenario: Not enough space
- **WHEN** the cloud-only files do not fit in the free space
- **THEN** it exits with a non-zero status before reading any file, and prints the space needed and free

### Requirement: Archive options
`--folder PATH` SHALL set the folder of the archive ("Folder options"). `--ignore PATTERN` (repeatable) SHALL leave out more names, on top of the rules in the settings. A path that cannot be a folder of the archive, a missing folder, a settings file that cannot be read when the rules are needed, or a catalog that cannot be used SHALL end the command with a non-zero status and a message, before any file is read.

#### Scenario: Invalid collection
- **WHEN** the user runs `icedepot archive FOLDER --dry-run --folder "a/../b"`
- **THEN** it exits with a non-zero status and a message that says why

### Requirement: Archive command
`icedepot archive FOLDER` without `--dry-run` SHALL scan, hash and print the plan as the dry run does, then archive it with one line per file. It SHALL print a summary (files and bytes uploaded and verified, aliases recorded, files already archived, every file not archived with the reason), then the safe-to-delete report for the folder, and end with a line saying local files were not changed. It SHALL exit with a non-zero status when any file was not archived.

#### Scenario: First archive
- **WHEN** the user runs `icedepot archive ~/Pictures/2019` while signed in, with a healthy bucket, and confirms
- **THEN** the files are uploaded and verified, the summary gives their number and size, the report says the whole folder is safe to delete, and the command exits with status 0

#### Scenario: Nothing to do
- **WHEN** every file of the folder is already archived
- **THEN** it says there is nothing to upload, asks nothing, prints the safe-to-delete report, and exits with status 0

#### Scenario: Stopped with Ctrl+C
- **WHEN** the user presses Ctrl+C during the uploads
- **THEN** the summary covers the files done so far, says to run the same command again to carry on, and the command exits with status 130

#### Scenario: Some files fail
- **WHEN** one file changes during the archive
- **THEN** the other files are archived, the summary lists that file as changed since hashing and left in place, the report lists it as not safe, and the command exits with a non-zero status

### Requirement: Archive checks before reading files
Before reading any file, `icedepot archive FOLDER` without `--dry-run` SHALL stop with a non-zero status and a message when the user is not signed in through the IceDepot role, or when the bucket health check finds a problem.

#### Scenario: Not signed in
- **WHEN** the user runs `icedepot archive FOLDER` without an AWS sign-in
- **THEN** it exits with a non-zero status, says how to sign in, and reads no file

#### Scenario: Bucket problem
- **WHEN** the bucket health check reports a problem, such as public access not blocked
- **THEN** it exits with a non-zero status, names the problem, and reads no file

### Requirement: Archive confirmation
Before uploading, `icedepot archive FOLDER` SHALL print the cost estimate as the dry run does, then ask the user to confirm, naming the number and size of files to upload, the bucket, the estimated one-time cost and cost per month (or that no estimate is available), and reminding that Deep Archive bills each file for at least 180 days. `--yes` SHALL skip the question. Without a yes, nothing SHALL be uploaded or written to the catalog.

#### Scenario: Question with the cost
- **WHEN** the user runs `icedepot archive FOLDER` with files to upload
- **THEN** the question names the estimated one-time cost and cost per month before the 180-day reminder

#### Scenario: Question without an estimate
- **WHEN** the price data cannot be read or has no rates for the bucket's region
- **THEN** the question says the cost estimate is not available before the 180-day reminder

#### Scenario: User says no
- **WHEN** the user answers no
- **THEN** nothing is uploaded, the catalog is unchanged, and the command exits with a non-zero status

#### Scenario: Unattended run
- **WHEN** the user runs `icedepot archive FOLDER --yes`
- **THEN** it uploads without asking

### Requirement: Note option on archive
`icedepot archive FOLDER --note PATH` SHALL check `PATH` before reading any file, then write the "where did my files go" note there after the report, as a new file only. When the note cannot be written, the command SHALL say why and exit with a non-zero status. `--note` SHALL NOT be accepted with `--dry-run`.

#### Scenario: Archive with a note
- **WHEN** the user runs `icedepot archive FOLDER --yes --note where.txt` and every file is archived
- **THEN** `where.txt` is created with the safe files and the command exits with status 0

#### Scenario: Note with a dry run
- **WHEN** the user runs `icedepot archive FOLDER --dry-run --note where.txt`
- **THEN** it exits with a non-zero status, reads no file and writes no note

### Requirement: Report failure after the uploads
When the safe-to-delete report cannot be made after the uploads (for example the folder is gone), `icedepot archive` SHALL say so, still print the summary and the line about local files, and exit with a non-zero status.

#### Scenario: Folder gone before the report
- **WHEN** the folder cannot be listed again after the uploads
- **THEN** the summary is printed, the command says the report could not be made and to run `icedepot report` later, and exits with a non-zero status

### Requirement: Report command
`icedepot report FOLDER` SHALL print the safe-to-delete report from the catalog, with `--folder PATH`, `--no-keep-name` and `--ignore PATTERN` as for `archive`, and `--note PATH` to write the note. It SHALL NOT hash files. It SHALL exit with status 0 once the report is printed, and with a non-zero status when the folder, the folder of the archive, the settings or the catalog cannot be used, or the note cannot be written.

#### Scenario: Report after an archive
- **WHEN** the user runs `icedepot report ~/Pictures/2019 --offline` after archiving that folder
- **THEN** it says the whole folder is safe to delete and exits with status 0, without reading file contents or calling AWS

#### Scenario: No catalog yet
- **WHEN** the user runs `icedepot report FOLDER --offline` with no catalog
- **THEN** every file is listed as not archived, no catalog file is created, and the command exits with status 0

### Requirement: Cost estimate in the archive output
`icedepot archive FOLDER`, with or without `--dry-run`, SHALL print the cost estimate after the plan when the plan has files to upload, at the rates of the bucket's region: the region the archive signs in to (the local settings, then the AWS CLI's saved region, then us-east-1). The dry run SHALL find that region from local settings only. When no estimate can be made, it SHALL say why instead. It SHALL print no estimate when there is nothing to upload.

#### Scenario: First dry run
- **WHEN** the user runs `icedepot archive ~/Pictures/2019 --dry-run` with no catalog yet
- **THEN** the cost estimate follows the plan, before the line saying nothing was uploaded or changed

#### Scenario: Nothing to upload
- **WHEN** every file of the folder is already archived
- **THEN** no cost estimate is printed

#### Scenario: Region from the AWS CLI
- **WHEN** IceDepot's settings name no region and the AWS CLI's saved region is ap-southeast-1
- **THEN** the dry run's estimate uses the Asia Pacific (Singapore) rates

### Requirement: Cost estimate contents
The printed estimate SHALL give the one-time upload cost with the number of requests and checks, the storage cost per month, the least storage charge for the 180-day minimum, the region and the date of the prices, and the number of thumbnails included.

#### Scenario: Estimate lines
- **WHEN** a dry run plans 2 small files in us-east-1
- **THEN** it prints the upload cost with 2 upload requests and 2 checks, the storage per month, the least storage charge, and the region and date of the prices

#### Scenario: Thumbnails counted
- **WHEN** a dry run plans one JPEG and one MP4
- **THEN** the estimate says it includes 3 thumbnails

### Requirement: Thumbnails in the archive summary
The summary of `icedepot archive FOLDER` SHALL give the number of thumbnails made and list every archived file whose thumbnail was not made, with the reason. A thumbnail not made SHALL NOT change the exit status.

#### Scenario: Thumbnail not made
- **WHEN** a damaged `broken.jpg` is archived with other files
- **THEN** the summary lists `broken.jpg` under files without a thumbnail, with the reason, and the command exits with status 0

### Requirement: Snapshot after an archive
At the end of every `icedepot archive FOLDER` run that wrote to the catalog, IceDepot SHALL save a catalog snapshot and say which one, or that the newest is up to date. A dry run, or a run where the user does not confirm, SHALL NOT save one. A snapshot that cannot be saved SHALL be reported with a hint to run `icedepot snapshot`, and SHALL NOT change the exit status.

#### Scenario: Snapshot saved
- **WHEN** a folder is archived
- **THEN** the output names the snapshot saved under `_catalog/`

#### Scenario: Snapshot refused
- **WHEN** S3 refuses the snapshot upload after a successful archive
- **THEN** the output says the snapshot was not saved and to run `icedepot snapshot`, and the command exits with status 0

### Requirement: Snapshot command
`icedepot snapshot` SHALL save a catalog snapshot now, under the same rules, and exit with 1 when it cannot be saved or the user is not signed in.

#### Scenario: Snapshot on demand
- **WHEN** the user runs `icedepot snapshot` while signed in
- **THEN** a snapshot is saved, or the output says the newest one is up to date

### Requirement: Rebuild command
`icedepot rebuild-catalog` SHALL rebuild the catalog from the bucket, print the base used, the counts and every problem, unrecoverable object and missing object, then replace the local catalog's records of that bucket with the rebuilt records of that bucket, keeping the records of other buckets. `--from-manifests` SHALL skip snapshots and `--snapshot KEY` SHALL name the snapshot to start from. It SHALL exit with 1 when the user says no or anything was listed, else 0.

#### Scenario: Rebuild with no local catalog
- **WHEN** the user runs `icedepot rebuild-catalog` and there is no local catalog
- **THEN** the local catalog is created with the rebuilt records without a question

#### Scenario: Other bucket kept
- **WHEN** the local catalog holds records in another bucket and the user rebuilds the catalog of the signed-in bucket
- **THEN** the records of the other bucket are still in the local catalog

### Requirement: Rebuild keeps the old catalog
When the local catalog holds any record, `icedepot rebuild-catalog` SHALL ask before replacing it (`--yes` skips the question) and SHALL first keep a copy of it as `catalog-before-rebuild-<UTC time>.sqlite` in the same folder.

#### Scenario: Rebuild with a catalog in place
- **WHEN** the user runs `icedepot rebuild-catalog` and answers yes
- **THEN** the local catalog holds the rebuilt records, and a `catalog-before-rebuild-…sqlite` copy of the old one is next to it

#### Scenario: User says no
- **WHEN** the user answers no to the replace question
- **THEN** the local catalog is unchanged, no copy is made, and the command exits with 1

### Requirement: Archive and snapshot take the write lock
`icedepot archive FOLDER` SHALL look at `icedepot.json` before it reads the folder and stop when another run holds the lock, the file is unreadable or its layout is newer. It SHALL take the lock after the user confirms, write the bucket README when needed, and release the lock with the new catalog generation when it ends. `icedepot snapshot` SHALL take the lock before saving and release it after. Both SHALL exit with 1 when the lock is busy. A dry run SHALL NOT read or write `icedepot.json`.

#### Scenario: Busy before hashing
- **WHEN** another computer holds the lock and the user runs `icedepot archive FOLDER`
- **THEN** the folder is not hashed, nothing is uploaded, and the command exits with 1

#### Scenario: Snapshot while another computer archives
- **WHEN** another computer holds the lock and the user runs `icedepot snapshot`
- **THEN** no snapshot is saved and the command exits with 1

### Requirement: Unlock command
`icedepot unlock` SHALL show the lock in `icedepot.json` and, after the user confirms (`--yes` skips the question), write the file again without the lock. When the lock changed between the question and the answer, it SHALL change nothing, say why and exit with 1. With no lock it SHALL say so and exit with 0. When the file is unreadable, it SHALL offer to replace it with a new one. When its layout is newer, it SHALL change nothing and exit with 1.

#### Scenario: Stale lock removed
- **WHEN** a lock held by `laptop` is in `icedepot.json` and the user runs `icedepot unlock` and answers yes
- **THEN** `icedepot.json` has no lock, its catalog generation is unchanged, and the command exits with 0

#### Scenario: User says no
- **WHEN** the user answers no
- **THEN** `icedepot.json` is unchanged and the command exits with 1

#### Scenario: Renewed before the answer
- **WHEN** `laptop` renews its lock while the question is on the screen, and the user answers yes
- **THEN** the lock stays, and the command says IceDepot is still working on `laptop` and exits with 1

### Requirement: Keep the computer awake during long commands
`icedepot archive FOLDER` SHALL keep the computer awake while it hashes the files and builds the plan, and again while it uploads, verifies, prints the report and saves the snapshot. It SHALL NOT keep it awake while it waits for the answer to the confirmation question. `icedepot archive FOLDER --dry-run` and `icedepot scan FOLDER --hash` SHALL keep it awake while they hash, and `icedepot rebuild-catalog` while it reads the bucket. Keep-awake SHALL NOT change any command's exit status.

#### Scenario: Archive on macOS or Windows
- **WHEN** the user runs `icedepot archive FOLDER` and confirms
- **THEN** the computer is kept awake while hashing and while uploading, not while the question waits for an answer

#### Scenario: Quick commands
- **WHEN** the user runs `icedepot scan FOLDER` without `--hash`, `icedepot report` or `icedepot status`
- **THEN** keep-awake is not used

### Requirement: Keep-awake line in the output
A command that keeps the computer awake SHALL print one line the first time: that the computer is kept awake until the command finishes, that the screen can still turn off and that closing a laptop's lid can still put it to sleep; or that IceDepot cannot keep the computer awake on this system. When keep-awake fails, the command SHALL print the reason. Both the not-available and the failed lines SHALL say to run the same command again if the computer goes to sleep.

#### Scenario: Kept awake
- **WHEN** keep-awake is turned on for `icedepot archive`
- **THEN** the output says once that the computer is kept awake until the command finishes

#### Scenario: Not available
- **WHEN** a long command runs on a system without keep-awake
- **THEN** the output says IceDepot cannot keep this computer awake and to run the same command again if it goes to sleep, and the command goes on

#### Scenario: Failed
- **WHEN** keep-awake fails to turn on
- **THEN** the output gives the reason and the same hint, and the command goes on

### Requirement: Stopping the server during a page run
When `icedepot serve` stops (Ctrl+C) while a page run is under way, it SHALL ask the run to stop after the current file and wait for it, so that its records are written and the archive lock released. It SHALL print that, and that Ctrl+C again quits at once. When a folder is only being read, it SHALL say that IceDepot goes on with it the next time it starts, and end within 10 seconds. A second Ctrl+C SHALL quit at once, saying what happens to the records and the lock.

#### Scenario: Ctrl+C during a page upload
- **WHEN** the user presses Ctrl+C in the terminal while the page uploads files
- **THEN** the upload ends after the current file with its manifest written and the lock released, and the terminal says the run stopped

#### Scenario: Ctrl+C twice
- **WHEN** the user presses Ctrl+C again while IceDepot waits for the run
- **THEN** IceDepot quits at once and says the next archive run finishes the records and the lock clears by itself

#### Scenario: Ctrl+C while a folder is read
- **WHEN** the user presses Ctrl+C while the page reads a folder and uploads nothing
- **THEN** IceDepot says it goes on with it the next time it starts, and stops

### Requirement: Unfinished runs in the archive output
`icedepot archive FOLDER` SHALL say which earlier runs it finished (see archive-upload, "Finish runs left unfinished") and which it could not, also when there is nothing to upload.

#### Scenario: Earlier run finished
- **WHEN** an earlier run was closed before its last step and the user archives a folder with nothing left to upload
- **THEN** the output says the records of 1 earlier run were finished

### Requirement: Bucket of the dry run and the report
`icedepot archive --dry-run` SHALL plan for the bucket the next archive would use: the account of the last bucket archived to, in the region IceDepot signs in to. `icedepot report` SHALL check against the last bucket archived to on this computer. Both SHALL print that bucket, or say that no bucket is known yet, without any AWS call.

#### Scenario: Region changed
- **WHEN** the folder was archived in `icedepot-123456789012-us-east-1` and the region is now set to `eu-west-1`
- **THEN** the dry run plans for `icedepot-123456789012-eu-west-1` and lists every file to upload

#### Scenario: Report names its bucket
- **WHEN** the user runs `icedepot report ~/Pictures/2019` after archiving that folder
- **THEN** it names the bucket it checked and says the whole folder is safe to delete

#### Scenario: First dry run
- **WHEN** the user runs `icedepot archive FOLDER --dry-run` with no catalog yet
- **THEN** it says no bucket is known yet and plans every file for upload

### Requirement: Preview options on archive
`icedepot archive FOLDER` SHALL make photo previews and video clips by default, at 512 pixels and 5 seconds. `--preview-size 1024` SHALL make 1024-pixel photo previews and `--clip-length 10` 10-second clips instead; any other value SHALL be refused before the folder is read. `--no-previews` SHALL turn off photo previews and `--no-clips` SHALL turn off video clips for that archive, including its cost estimate.

#### Scenario: No clips
- **WHEN** the user runs `icedepot archive FOLDER --no-clips --yes` on a folder with a video
- **THEN** the video gets its poster and grid thumbnail and no clip

#### Scenario: Larger previews
- **WHEN** the user runs `icedepot archive FOLDER --preview-size 1024 --clip-length 10 --yes` on a folder with a photo and a video
- **THEN** the photo gets `p1024` and the video `clip480`, and the estimate names 1024 px photos and 10-second clips

#### Scenario: Size not offered
- **WHEN** the user runs `icedepot archive FOLDER --preview-size 1600`
- **THEN** the command exits with a usage error and reads nothing

### Requirement: Previews in the archive output
The printed cost estimate SHALL say how many previews it includes when there are any, and of which sizes. The summary of `icedepot archive FOLDER` SHALL give the number of previews made and list every archived photo, video or PDF that got no preview for a reason not already given for its thumbnail, with the reason. A preview not made SHALL NOT change the exit status.

#### Scenario: Estimate with previews
- **WHEN** a dry run plans one JPEG and one MP4 with previews and clips on
- **THEN** the estimate says it includes 2 previews (512 px photos, 5-second video clips)

#### Scenario: Summary
- **WHEN** a JPEG and an MP4 are archived on Linux with ffmpeg installed
- **THEN** the summary says 2 previews were made

### Requirement: Preview command
`icedepot preview KEY` SHALL find the archived file at that bucket key in the catalog, fetch its largest preview (the clip for a video, the photo preview for a photo, else the poster or grid thumbnail) from the local cache or the bucket, and print where the local copy is. It SHALL never request a restore.

#### Scenario: Video clip
- **WHEN** the user runs `icedepot preview "data/trips/a.mp4"` for a video archived with a clip
- **THEN** the clip is saved in the local preview cache and the command prints its path

#### Scenario: Not archived
- **WHEN** the key is not in the catalog
- **THEN** the command exits with a non-zero status and a message

### Requirement: Preview output file
`icedepot preview KEY --output FILE` SHALL also copy the preview to a new file and SHALL never replace an existing file.

#### Scenario: Output file exists
- **WHEN** the user gives `--output` a file that already exists
- **THEN** the command exits with a non-zero status and the file is unchanged

### Requirement: Folders command
`icedepot folders` SHALL print the folders at the top of the archive with their number of files and total size. `icedepot folders FOLDER [PATH]` SHALL take a path such as `photo/mobile` too, and SHALL print that folder's subfolders and then its files, with sizes and dates, reading only the local catalog. A folder with no file in it SHALL be marked as empty. An unknown folder SHALL end with a non-zero status and a message.

#### Scenario: Collections
- **WHEN** the user runs `icedepot folders` after archiving the folder `photos-2019`
- **THEN** it prints `photos-2019` with its number of files and total size

#### Scenario: Unknown folder
- **WHEN** the user runs `icedepot folders photos-2019 nowhere`
- **THEN** it prints that there is no such folder and exits with a non-zero status

### Requirement: Timeline command
`icedepot timeline` SHALL print the months that have archived files, newest first, with their number of files. `icedepot timeline YYYY-MM` SHALL print that month's files, oldest first. A month written another way SHALL end with a non-zero status and a message.

#### Scenario: One month
- **WHEN** the user runs `icedepot timeline 2019-07`
- **THEN** it prints the files dated July 2019 with their folder, path, size and date

### Requirement: Share command
`icedepot share KEY [--hours N] [--preview]` SHALL make a share link to the archived file at that bucket key (specs/share-links): the file itself by default, its preview with `--preview`, lasting `--hours` (1 to 12, default 12). It SHALL print the link once, when it ends in the computer's local time, why it ends sooner than asked when it does, and the download cost reminder, and SHALL exit 1 with the reason when no link can be made. It SHALL never request a restore.

#### Scenario: Restored file
- **WHEN** `icedepot share data/trips/IMG_1.jpg --hours 3` runs for a restored file
- **THEN** it prints the link and that it works for about 3 hours

#### Scenario: Not restored
- **WHEN** the file has no restored copy
- **THEN** it exits 1, prints no link and says to restore it first

### Requirement: Names shown safely in the terminal
File names, keys and paths that come from the catalog or the restore file SHALL be printed with control characters shown as escapes (for example `\x1b`), in search results, folder and timeline listings, restore lists, download results and share links, because the catalog can hold names from other computers.

#### Scenario: Escape character in a file name
- **WHEN** the catalog holds a file named `samui<ESC>[2Jx.jpg` and the user searches for `samui`
- **THEN** the result line shows `samui\x1b[2Jx.jpg` and no escape character reaches the terminal

### Requirement: Speed limit and pause on the command line
`icedepot archive FOLDER --speed-limit MBITS` SHALL limit the upload speed of originals to MBITS megabits per second (0.1 to 10,000). When the command runs in a terminal, it SHALL say when the uploads start that pressing Enter pauses and resumes them, and each Enter SHALL pause or resume the run and print that it did. Ctrl+C SHALL still stop the run, paused or not.

#### Scenario: Limited archive
- **WHEN** the user runs `icedepot archive FOLDER --speed-limit 10` and confirms
- **THEN** the files are uploaded at 10 Mbit/s or less, and the command prints the limit

#### Scenario: Pause with Enter
- **WHEN** the user presses Enter during the uploads, then Enter again
- **THEN** the command prints that the uploads are paused, then that they carry on, and the run finishes as usual

#### Scenario: Out of range
- **WHEN** the user runs `icedepot archive FOLDER --speed-limit 0`
- **THEN** it exits with a non-zero status and a message giving the range, before reading any file

### Requirement: Chunked mode on the command line
`icedepot archive FOLDER --chunked` SHALL archive the folder in chunks of at most 5 GB to download, and `--chunk-size GB` SHALL set the size (1 to 1,000) and turn chunked mode on. Before reading, the command SHALL print the chunks, the files already archived that it will not read, and the upper-bound cost estimate, then ask once (unless `--yes`). With `--dry-run` it SHALL print the same and read no file. A run stopped with Ctrl+C SHALL exit with status 130.

#### Scenario: Chunked dry run
- **WHEN** the user runs `icedepot archive FOLDER --chunked --dry-run`
- **THEN** the chunks and the upper-bound estimate are printed, no file is read and nothing is changed

### Requirement: Chunked run output
For each chunk the command SHALL print how many files were read and how many are to upload, the progress and the chunk's summary; when more chunks follow, it SHALL print how many files are safe to delete so far and save a catalog snapshot. At the end it SHALL print the chunks done, the totals, the files and chunks not started when the run stopped, then the safe-to-delete report and the note when asked.

#### Scenario: Chunked archive
- **WHEN** the user runs `icedepot archive ~/iCloud --chunked` on a folder of three chunks and confirms
- **THEN** each chunk is printed as it is read, uploaded and verified, a snapshot is saved between chunks, and the run ends with the totals and the safe-to-delete report

### Requirement: Waiting text on the command line
While a chunked run waits for space, the command SHALL print the space needed and free, the files and folders safe to delete so far, how to free space (delete files listed as safe, then empty the Trash or bin, or make files online-only again, such as Remove Download in Finder), that IceDepot never removes files itself, and that it checks again and carries on by itself.

#### Scenario: Waiting
- **WHEN** the next chunk does not fit on the disk
- **THEN** the command prints the space needed and free, the files safe to delete so far and how to free space, and carries on by itself once there is room

#### Scenario: Not enough space without chunked mode
- **WHEN** the cloud-only files of a folder do not fit on the disk and `--chunked` is not given
- **THEN** the command fails as before, without reading any file, and says that `--chunked` archives the folder a few GB at a time

### Requirement: Delete from the archive on the command line
`icedepot delete KEY...` SHALL show the delete plan and the early-deletion charge, then ask the person to type `delete`, and delete only on that answer. It SHALL print each deleted key, the number of thumbnails and previews removed, the deletion record and the snapshot saved, and exit with a non-zero status when nothing was deleted or the run stopped part way.

#### Scenario: Confirmed
- **WHEN** the user runs `icedepot delete data/trips/IMG_1.jpg` and types `delete`
- **THEN** the file is deleted and the command prints `Deleted: data/trips/IMG_1.jpg`

#### Scenario: Not confirmed
- **WHEN** the user types anything else
- **THEN** the command prints `Nothing was deleted.` and exits with a non-zero status

### Requirement: Archive chosen files
`icedepot archive` SHALL take one folder, or one or more files of the same folder. For files, the name of the chosen folder SHALL be the name of the folder they are in, and each file SHALL get the key it has when the whole folder is archived. `--chunked` with files SHALL be refused.

#### Scenario: Files, then their folder
- **WHEN** the user archives `2019/a.jpg`, then the folder `2019`
- **THEN** `a.jpg` is stored as `data/2019/a.jpg` and the second run finds it already archived

### Requirement: Report syncs first
When signed in, `icedepot report` SHALL sync the catalog with the bucket before building the report, as `icedepot archive` does. A failed sync SHALL NOT stop the report. With `--offline` it SHALL NOT sign in or make any network call.

#### Scenario: Deleted on another computer
- **WHEN** a file was deleted from the archive on another computer, and the user runs `icedepot report` on this computer while signed in
- **THEN** the catalog is synced first, and the file's local copy is not listed as safe to delete

### Requirement: Report without a sync says how old the catalog is
When `icedepot report` does not sync (not signed in, offline, `--offline`, the sync failed, or it was left for later), it SHALL say why, when this computer's catalog last matched the bucket (or that it never did), and that a file deleted from the archive since then on another computer may still be listed as safe to delete.

#### Scenario: Not signed in
- **WHEN** the user runs `icedepot report FOLDER` while not signed in
- **THEN** the report is printed from the local catalog, with a line giving the time of the last sync and the warning

### Requirement: Lock in the status
`icedepot status` SHALL name the computer that holds the archive lock, since when and until when, while the lock has not expired. A lock alone SHALL NOT change the exit status.

#### Scenario: Another computer is archiving
- **WHEN** `laptop` holds the lock and the user runs `icedepot status`
- **THEN** the output names `laptop` and the command exits with 0 when the bucket is healthy

### Requirement: Stopped by the system
When the system asks `icedepot serve` to stop (SIGTERM on macOS and Linux), it SHALL do the same as after Ctrl+C and exit with status 0. The system does not wait for ever: when the file under way has not ended after 60 seconds, IceDepot SHALL give the archive lock back and stop in the middle of that file.

#### Scenario: Logout during an upload
- **WHEN** the user logs out while the background service uploads a small file
- **THEN** that file is archived, the records are written, the lock is given back and the link file is emptied

#### Scenario: Very large file
- **WHEN** the file under way needs 10 more minutes
- **THEN** after 60 seconds the lock is given back and IceDepot stops, and archiving the folder again carries on

### Requirement: Stopping during a catalog sync or an audit
When `icedepot serve` stops while the page syncs the catalog or runs an audit, it SHALL say that it waits for that, not for an archive run.

#### Scenario: Ctrl+C during a sync
- **WHEN** the user presses Ctrl+C while the catalog is synced
- **THEN** the terminal says that a catalog sync or an audit is still going, and does not speak of an archive run

### Requirement: Settings command
`icedepot settings` SHALL print how much room the saved previews take, their limit and their folder, and the files left out of the archive. `--preview-limit GB` SHALL save a new limit, a whole number from 1 to 1,000, and make room at once when the saved previews take more. Another value SHALL be refused with status 1 and change nothing. The command SHALL make no AWS call.

#### Scenario: Change the limit
- **WHEN** the user runs `icedepot settings --preview-limit 10`
- **THEN** the limit is 10 GB from now on, also for the web app that is already running

#### Scenario: Refused limit
- **WHEN** the user runs `icedepot settings --preview-limit 0`
- **THEN** the command names the range, exits with status 1, and the limit is unchanged

### Requirement: Delete by place on the command line
`icedepot delete --place PLACE`, which can be given several times, SHALL delete a folder or a file by the place `icedepot folders` shows, with the rules of a delete by place (specs/archive-delete). It SHALL print the plan, then ask for the word `delete` when a file leaves the archive, and for a yes when every file stays. It SHALL exit with a non-zero status when nothing was changed or the run stopped part way. Keys and `--place` together SHALL be refused.

#### Scenario: Folder
- **WHEN** the user runs `icedepot delete --place trips/Samui` and types `delete`
- **THEN** the files found nowhere else are deleted, the others stay at their other places, and the command prints how many of each

#### Scenario: Nothing there
- **WHEN** no archived file is at the place given
- **THEN** the command says so and exits with a non-zero status

### Requirement: The report comes after the catalog is saved
`icedepot archive` SHALL print what is safe to delete, also between chunks, only after it saved the catalog, which takes in what another computer changed. When the catalog cannot be saved, it SHALL say when it last matched the bucket, and that a file deleted on another computer since then may still be listed as safe to delete.

#### Scenario: Deleted on another computer meanwhile
- **WHEN** the archive holds the photos of `work` in `family`, `icedepot archive work` waits for the answer to its question, and another computer deletes `family`
- **THEN** the report does not call the photos of `work` safe to delete

### Requirement: Files to leave out on the command line
`icedepot settings` SHALL change the files left out of the archive (specs/leave-out-rules). `--leave-out NAME` and `--leave-out-type TYPE` SHALL add a rule, `--keep NAME` and `--keep-type TYPE` SHALL take one back, all four repeatable, and `--smaller-than SIZE` and `--larger-than SIZE` SHALL set a size, or none with `none`. A value that cannot be used SHALL be refused with status 1 and change nothing.

#### Scenario: Leave out a name
- **WHEN** the user runs `icedepot settings --leave-out '*.bak' --larger-than 4GB`
- **THEN** the command prints both rules, and they count from now on, also for the web app that is already running

#### Scenario: Take back a rule that is not there
- **WHEN** the user runs `icedepot settings --keep '*.old'` and that name is not left out
- **THEN** the command says so, exits with status 1, and changes nothing

### Requirement: Folder options
`--folder PATH` SHALL set the folder of the archive for `archive` and `report`, with the name of the chosen folder added unless `--no-keep-name` is given (specs/archive-folders). `--collection PATH`, from earlier versions, SHALL mean exactly that folder, and SHALL be refused together with `--folder`.

#### Scenario: Folder and name
- **WHEN** the user runs `icedepot archive ~/Pictures/2016 --folder photo --dry-run`
- **THEN** it says the files go to `photo/2016`, and with `--no-keep-name` to `photo`

#### Scenario: A script from before
- **WHEN** a script runs `icedepot archive ~/Pictures/2016 --collection Trips`
- **THEN** the files go to `Trips`, as before

#### Scenario: Archived before
- **WHEN** `~/Pictures/2016` was archived to `photo/2016` and the user runs `icedepot archive ~/Pictures/2016`
- **THEN** its new files go to `photo/2016`, and the command says so

### Requirement: Delete sign-in command
`icedepot delete-sign-in` SHALL print how old the sign-in with MFA may be for a delete (specs/delete-sign-in). With `1`, `3`, `7`, `14`, `30` or `session` it SHALL change it. When nothing could be shown or changed it SHALL say why and exit with a non-zero status.

#### Scenario: Change it
- **WHEN** the user runs `icedepot delete-sign-in 7` just after a sign-in with MFA
- **THEN** it says that deleting needs a sign-in with MFA in the last 7 days

#### Scenario: Not a choice
- **WHEN** the user runs `icedepot delete-sign-in 365`
- **THEN** it lists the choices, changes nothing and exits with a non-zero status

### Requirement: S3 folders of a folder
`icedepot folders FOLDER --s3` SHALL print each S3 folder that holds files of that folder, with the number of files and its address in the AWS console, instead of the content. For a folder with no file it SHALL say that S3 holds nothing for it. Without a folder, `--s3` SHALL end with a non-zero status and a message.

#### Scenario: Moved folder
- **WHEN** `trips/Samui` was moved to `Family/Samui` and the user runs `icedepot folders Family/Samui --s3`
- **THEN** it prints `data/trips/Samui/` with its number of files and its address
