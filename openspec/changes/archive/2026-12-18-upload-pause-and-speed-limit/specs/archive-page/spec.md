# Spec Delta

## ADDED Requirements

### Requirement: Pause and speed limit on the page
While an upload runs, the page SHALL offer a "Pause" button next to "Stop", and once paused SHALL say the upload is paused and offer "Resume" instead. The confirmation step and the running upload SHALL offer a speed limit field in Mbit/s (empty for no limit). A valid value SHALL apply to the run at once; a value that is not a number from 0.1 to 10,000 SHALL leave the limit unchanged and the page SHALL say why. The page SHALL show the limit in force.

#### Scenario: Pause and resume on the page
- **WHEN** the user presses Pause during an upload, then Resume
- **THEN** the page says the upload is paused and shows Resume, and after Resume it shows the progress and Pause again

#### Scenario: Set a limit while uploading
- **WHEN** the user enters 5 in the speed limit field during an upload
- **THEN** the run is limited to 5 Mbit/s and the page shows that limit

#### Scenario: Invalid limit
- **WHEN** the user enters "fast" in the speed limit field
- **THEN** the limit is unchanged and the page says to enter a number of Mbit/s from 0.1 to 10,000
