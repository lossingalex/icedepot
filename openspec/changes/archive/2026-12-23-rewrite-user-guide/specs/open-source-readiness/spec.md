# open-source-readiness Specification

## ADDED Requirements

### Requirement: User guide
The repository SHALL have a user guide in `docs/guide/`, linked from `README.md`, that covers every feature a user can reach on the pages or in a terminal, from installing and the AWS setup to restoring files and deleting from the archive. It SHALL be written in plain words for people who do not know AWS or a terminal.

#### Scenario: Someone who never used a terminal
- **WHEN** a person opens the guide for the first time
- **THEN** its first page says what to read in order, and the steps to install, set up and sign in need no other document of the project

### Requirement: The guide follows the app
The guide SHALL name buttons and pages as the app does. A change to a feature SHALL update the guide in the same pull request.

#### Scenario: A button gets a new name
- **WHEN** a change renames a button that the guide names
- **THEN** the same pull request changes the guide

### Requirement: Technical parts are marked
In the guide's pages for everyone, details on AWS services, file formats, internal files and terminal options SHALL be in parts marked "For technical users" that are closed at first, unless the task can only be done in a terminal. Pages wholly for technical users SHALL say so at the top.

#### Scenario: Reading without the technical parts
- **WHEN** a person leaves every technical part closed
- **THEN** the pages still say all they need to archive, look through and restore files

### Requirement: Pictures of the guide are made up
Pictures in the guide SHALL show generated or openly licensed files, a made-up user and a fake account number only.

#### Scenario: New picture
- **WHEN** a picture of the app is added to the guide
- **THEN** it shows no real file, name, bucket or account
