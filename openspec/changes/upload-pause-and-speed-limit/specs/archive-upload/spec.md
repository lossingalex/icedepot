# Spec Delta

## ADDED Requirements

### Requirement: Upload speed limit
An archive run SHALL accept an optional speed limit in megabits per second, from 0.1 to 10,000. With a limit, the bytes of each upload of an original SHALL be sent in small blocks, paced so the average rate stays at or under the limit, including within one part of a large file. A new limit SHALL apply from the next block. Thumbnails, previews and manifests SHALL NOT be paced. Without a limit, uploads SHALL be sent as fast as the line allows.

#### Scenario: Limited upload
- **WHEN** a 10 MB file is archived with a limit of 8 Mbit/s
- **THEN** sending it takes at least about 10 seconds, and S3 stores the same bytes with the same checksum

#### Scenario: Out of range
- **WHEN** a limit of 0 or of 20,000 Mbit/s is given
- **THEN** it is refused with a message giving the range, and nothing is uploaded

### Requirement: Pause and resume a run
An archive run SHALL be able to pause and resume. While paused, it SHALL send nothing new: a pause SHALL take effect before the next file or before the next part of a large file, never in the middle of a request. A large file paused between parts SHALL keep its unfinished upload, and resuming SHALL carry on from the next part. Stopping a paused run SHALL resume it first, so the stop takes effect as without a pause. Pausing SHALL NOT change what is archived, verified or recorded.

#### Scenario: Pause between files
- **WHEN** a run of 3 files is paused after the first file
- **THEN** no request for the second file is sent until it is resumed, and then the other 2 are archived and verified

#### Scenario: Pause between parts
- **WHEN** a run is paused during a file of 3 parts, after its first part
- **THEN** the second part is not sent until it is resumed, then the file is completed from its second part and verified

#### Scenario: Stop while paused
- **WHEN** the user stops a paused run
- **THEN** the run ends as a stopped run, after the current file
