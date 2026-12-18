# Spec Delta

## ADDED Requirements

### Requirement: Live Photo parts restored together
Adding a file to the restore basket SHALL also add the other part of its Live Photo, as defined in archive-browsing, when that part is verified in the same bucket.

#### Scenario: Add the still
- **WHEN** the user adds `IMG_0001.HEIC` and its Live Photo video `IMG_0001.MOV` is archived
- **THEN** both files are in the basket
