# Spec Delta

## ADDED Requirements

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
