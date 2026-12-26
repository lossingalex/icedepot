# command-line Specification Delta

## ADDED Requirements

### Requirement: S3 folders of a folder
`icedepot folders FOLDER --s3` SHALL print each S3 folder that holds files of that folder, with the number of files and its address in the AWS console, instead of the content. For a folder with no file it SHALL say that S3 holds nothing for it. Without a folder, `--s3` SHALL end with a non-zero status and a message.

#### Scenario: Moved folder
- **WHEN** `trips/Samui` was moved to `Family/Samui` and the user runs `icedepot folders Family/Samui --s3`
- **THEN** it prints `data/trips/Samui/` with its number of files and its address
