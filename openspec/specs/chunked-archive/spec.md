# chunked-archive Specification

## Purpose

Defines how IceDepot archives a folder larger than the free disk space, such as a cloud-synced folder whose files are mostly online-only, a few GB at a time: how the files are split into chunks, how each chunk is downloaded, archived and verified, how the run waits while the user frees space, and how a later run carries on without reading archived files again.

## Requirements

### Requirement: Chunks of a folder
In chunked mode, IceDepot SHALL split the files to read, in scan order, into chunks whose cloud-only files add up to at most the chunk size (5 GB by default, from 1 to 1,000 GB). A chunk SHALL close before a cloud-only file that would take it over the size. Files already on the disk SHALL join the chunk being filled. A cloud-only file larger than the chunk size SHALL get a chunk of its own.

#### Scenario: Split by download size
- **WHEN** a folder holds cloud-only files of 3, 3, 3 and 1 GB and a local file after the second one, with chunks of 6 GB
- **THEN** the first chunk holds the first two cloud-only files and the local file, and the second chunk holds the last two

#### Scenario: Large file
- **WHEN** a cloud-only file of 50 GB is in a folder archived in chunks of 10 GB
- **THEN** that file is a chunk of its own

#### Scenario: Chunk size out of range
- **WHEN** a chunk size of 0.5 GB or of 2,000 GB is given
- **THEN** it is refused with a message giving the range, and no file is read

### Requirement: One chunk at a time
In chunked mode, IceDepot SHALL archive one chunk at a time: wait until the chunk's cloud-only files fit on the disk with 1 GB to spare, hash the chunk's files, plan them against the catalog, upload, verify and write the chunk's manifest, then go on to the next chunk. Each chunk SHALL be its own batch. A file whose content was archived by an earlier chunk SHALL be recorded as an alias, not uploaded again.

#### Scenario: Three chunks
- **WHEN** a folder of three chunks is archived and the disk has room for each
- **THEN** three batches are written, each with its own manifest, and every file is archived and verified

#### Scenario: Duplicate in a later chunk
- **WHEN** a file in the third chunk has the same content as a file archived in the first chunk
- **THEN** it is recorded as another path of the archived file and nothing is uploaded for it

### Requirement: Waiting for space between chunks
When a chunk's cloud-only files do not fit on the disk with 1 GB to spare, IceDepot SHALL say once how much free space the chunk needs and how much there is, then check the free space again every 15 seconds and carry on by itself once the chunk fits. It SHALL read each file's size and cloud-only state again before each check, since files can be downloaded or made online-only in the meantime. It SHALL NOT delete, move, trash or make online-only any local file: freeing space is the user's step.

#### Scenario: User frees space
- **WHEN** the second chunk needs 6 GB free, the disk has 2 GB free, and the user later frees 5 GB
- **THEN** the run says it is waiting with both numbers, and carries on with the second chunk at the next check

#### Scenario: Space taken during the check
- **WHEN** the chunk fits at the check but the disk is full again when hashing starts
- **THEN** nothing is read and the run waits again

#### Scenario: Stop while waiting
- **WHEN** the user stops the run (Ctrl+C) while it waits for space
- **THEN** the run ends as stopped, what earlier chunks verified is kept with their manifests, and the chunks not started are reported

### Requirement: Carry on without reading archived files again
In chunked mode, IceDepot SHALL leave out of the chunks every file the catalog records as archived in the current bucket at the same path, with the same size and a modified time recorded for that path, and SHALL NOT read it. It SHALL report how many such files there are. No bucket known means no file is left out.

#### Scenario: Run again after a stop
- **WHEN** a chunked run stopped after its first chunk and the user runs the same command again
- **THEN** the files of the first chunk are listed as already archived and not read, and only the others are split into chunks

### Requirement: Upper-bound estimate without reading
Before a chunked run, IceDepot SHALL estimate the cost as if every file still to read were uploaded, without reading any file, and SHALL say that duplicates and files already archived are found as each chunk is read, so the real cost can only be lower.

#### Scenario: Estimate
- **WHEN** a chunked dry run lists 4 files to read
- **THEN** the estimate counts 4 uploads, and no file is read
