## MODIFIED Requirements

### Requirement: Resume an unfinished download
When a file is recorded as downloading, its file is still the file that download wrote, and it is not larger than the item, a new download of the basket SHALL resume it: it SHALL hash the bytes already there and ask S3 only for the rest (a `Range` request), appending to the same file. When the file is gone, the download SHALL start again at the same path.

#### Scenario: Stopped half way
- **WHEN** a download stopped after half of a file and the basket is downloaded again
- **THEN** only the second half is requested from S3 and the file is recorded as verified

## ADDED Requirements

### Requirement: A resume never appends to another file
When a download starts, IceDepot SHALL record which file it writes (its device and file number). When another file is at the recorded path, or no file was recorded (a download from before this record), a new download SHALL NOT touch that file and SHALL start again under a free name.

#### Scenario: Another file put at the same path
- **WHEN** a download stopped half way, its partial file was deleted, and another smaller file was put at the same path before the basket is downloaded again
- **THEN** that file is left as it is and the download goes to `name (restored).ext`
