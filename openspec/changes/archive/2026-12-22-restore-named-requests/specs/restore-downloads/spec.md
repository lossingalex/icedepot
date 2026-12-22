## ADDED Requirements

### Requirement: Show the downloaded files
On macOS and Windows the page of a request with downloaded files SHALL offer a button that shows them in the Finder or in File Explorer. The folder SHALL come from the download records, never from the browser. When it cannot be shown, the page SHALL say so. On other systems there SHALL be no such button and its route SHALL answer 404.

#### Scenario: Show in Finder
- **WHEN** the user on macOS presses the button after a download
- **THEN** the Finder shows the folder that holds the files

## MODIFIED Requirements

### Requirement: Download from the basket page
The page of a requested basket SHALL have a download form with the folder and a free-download mode box. Sending it SHALL check the basket's status with S3 and start the download in the background, and only one download SHALL run at a time. While it runs the page SHALL show the files and bytes done and keep them up to date: with JavaScript only that part changes, without it the page reloads itself. Every form SHALL carry the CSRF token.

#### Scenario: Download from the page
- **WHEN** the user sends the download form of a ready basket with a folder
- **THEN** the files are downloaded and verified, and the basket page shows them as downloaded with their paths

#### Scenario: Form without token
- **WHEN** the download form is sent without the CSRF token
- **THEN** it is refused and nothing is downloaded

### Requirement: Download states on the pages
The basket page SHALL show each file's download state and local path. The request form of the Restore page SHALL have the free-download mode box, and the Restore page SHALL show the allowance left and how much of it the basket takes.

#### Scenario: Allowance on the Restore page
- **WHEN** IceDepot downloaded 30 GB this month
- **THEN** the Restore page shows 70 GB left, counting only IceDepot's downloads on this computer
