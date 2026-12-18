# Spec Delta

## ADDED Requirements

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
