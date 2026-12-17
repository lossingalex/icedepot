## ADDED Requirements

### Requirement: Unexpected error during a run
A run that ends on an error IceDepot does not expect SHALL still, when it can, write the manifest of the objects already verified and finish the batch marked as stopped, then report the error.

#### Scenario: Unexpected error after the first file
- **WHEN** an error IceDepot does not expect ends a run of 2 files after the first is verified
- **THEN** the manifest lists the first file, the batch is finished and marked as stopped, and the error is reported

### Requirement: Finish runs left unfinished
A batch that a run never finished (the program was closed or crashed) SHALL be finished by the next archive run of the same bucket, also one with nothing to upload: its manifest is written and the batch is marked as stopped and recovered. Batches recorded by a catalog rebuild are left alone. A batch whose manifest cannot be written SHALL stay unfinished for the next run. The run SHALL say which batches it finished and which it could not.

#### Scenario: Closed during a run
- **WHEN** the program is closed after the first of 3 files is verified, then the same folder is archived again
- **THEN** the new run writes the old batch's manifest listing the first file, finishes that batch, says so, and uploads the other 2

#### Scenario: Manifest refused
- **WHEN** S3 refuses the old batch's manifest
- **THEN** the batch stays unfinished, the run says it is tried again next time, and the new run goes on

### Requirement: Manifest of a run left unfinished
The manifest of a batch left unfinished SHALL be written from the catalog, with the same lines as a run writes, except `uploaded_in_batch`, which is the batch itself. When the bucket already holds that manifest, it SHALL be kept as it is. A batch that recorded nothing SHALL be finished with no manifest.

#### Scenario: Manifest already in the bucket
- **WHEN** the program was closed after the manifest was written and before the batch was finished
- **THEN** the next run keeps that manifest as it is and finishes the batch

#### Scenario: Nothing recorded
- **WHEN** the program was closed before any file of the batch was verified
- **THEN** the next run finishes the batch and writes no manifest for it
