## MODIFIED Requirements

### Requirement: Catalog records during an archive
An archive that has anything to upload or to record SHALL start a batch in the catalog with the bucket's name, record each object in that bucket, with its region, as `uploading` as soon as S3 has stored it and as `verified` once checked, and finish the batch with its finish time, the number of files and bytes uploaded and a short report. A failed file SHALL NOT stop the other files.

#### Scenario: Batch finished
- **WHEN** an archive of 3 new files totalling 30 bytes completes
- **THEN** the catalog holds a finished batch with the bucket's name, 3 files and 30 bytes, and 3 verified objects in that bucket that name that batch

#### Scenario: Same folder in a second bucket
- **WHEN** a folder archived in one bucket is archived again in another bucket
- **THEN** every file is uploaded to the second bucket under the same key, and the catalog holds each object once per bucket

## ADDED Requirements

### Requirement: Plan and upload use the same bucket
An archive SHALL carry out a plan only in the bucket the plan was made for. A plan made for another bucket, or for no bucket, SHALL be refused before anything is uploaded or written to the catalog.

#### Scenario: Plan for another bucket
- **WHEN** a plan made for the bucket `A` is carried out in the bucket `B`
- **THEN** nothing is uploaded and the catalog is unchanged
