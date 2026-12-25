# about-page Specification

## Purpose

Defines the About page: the notice on risk, warranty and responsibility in plain words, where to give feedback, the facts about the project, and the ways to the page.

## Requirements

### Requirement: Notice in plain words
The page `/about` SHALL say in plain words that IceDepot is used at one's own risk, that it comes as is, under the Apache 2.0 license and without a warranty of any kind, and that the people who make it are not responsible if something goes wrong, lost or damaged files, a wrong click and costs on the AWS bill included. It SHALL name sections 7 and 8 of the Apache License 2.0 as the source, link to the license, and say that the license is what counts. It SHALL add no term of its own.

#### Scenario: Reading the notice
- **WHEN** the user opens the About page
- **THEN** it says there is no warranty and no responsibility for lost files, and links to the license

### Requirement: Advice to keep another copy
The About page SHALL advise to keep another copy of files that cannot be replaced, and SHALL not present this advice as part of the license.

#### Scenario: Files deleted from the computer
- **WHEN** the user reads the notice
- **THEN** it says that the archive is one copy, and may be the only one once the files on the computer are deleted

### Requirement: Feedback on GitHub
The About page SHALL invite the user to send ideas and bug reports to the project's page on GitHub, SHALL say that a GitHub account is needed and that everyone can read them, and SHALL give the private way to report a security problem.

#### Scenario: An idea
- **WHEN** the user presses the feedback button
- **THEN** GitHub's page for a new issue opens in a new tab

### Requirement: About the project
The About page SHALL show the installed version, the pre-alpha status, the license, links to the source code, the changes and the notices of included work, and that IceDepot is not affiliated with or endorsed by Amazon Web Services. It SHALL need no answer from AWS and load nothing from GitHub or another site.

#### Scenario: Offline
- **WHEN** the computer has no internet connection
- **THEN** the About page still opens with all its text

### Requirement: Way to the About page
On a wide screen, the bottom of the menu SHALL link to the About page with the installed version, on every page. The overview SHALL say that IceDepot comes without warranty and link to the About page, on every screen size and also when nothing is archived yet.

#### Scenario: From any page
- **WHEN** the user is in the library on a computer
- **THEN** the bottom of the menu leads to the About page

#### Scenario: First start on a phone screen
- **WHEN** nothing is archived and the overview is opened on a narrow screen
- **THEN** its last line says "without warranty" and leads to the About page

### Requirement: How it is tested
The About page SHALL say that IceDepot is tried by hand mainly on a Mac, that Windows and Linux rely on automated tests, and SHALL advise to try it with a few files first.

#### Scenario: On Windows
- **WHEN** a user on Windows reads the About page
- **THEN** it says that problems may slip through there, and to start with a few files
