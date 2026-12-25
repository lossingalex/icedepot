## MODIFIED Requirements

### Requirement: Notice in plain words
The page `/about` SHALL say in plain words that IceDepot is used at one's own risk, that it comes as is, under the Apache 2.0 license and without a warranty of any kind, and that the people who make it are not responsible if something goes wrong, lost or damaged files, a wrong click and costs on the AWS bill included. It SHALL name sections 7 and 8 of the Apache License 2.0 as the source, link to the license, and say that the license is what counts. It SHALL add no term of its own.

#### Scenario: Reading the notice
- **WHEN** the user opens the About page
- **THEN** it says there is no warranty and no responsibility for lost files, and links to the license

## ADDED Requirements

### Requirement: How it is tested
The About page SHALL say that IceDepot is tried by hand mainly on a Mac, that Windows and Linux rely on automated tests, and SHALL advise to try it with a few files first.

#### Scenario: On Windows
- **WHEN** a user on Windows reads the About page
- **THEN** it says that problems may slip through there, and to start with a few files
