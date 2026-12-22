## ADDED Requirements

### Requirement: The price shown is for the files requested
The request form of the Restore page SHALL say which files its price was worked out for. When the open basket holds other files at the time of the request, nothing SHALL be requested, and the page SHALL say so and show the files and the price again. The days requested SHALL be those of the price shown.

#### Scenario: File added in another tab
- **WHEN** the user adds a file in another tab after the Restore page showed a price, then presses the button of that page
- **THEN** nothing is requested, and the page shows the new basket and price

### Requirement: Named requests
The pages SHALL call a requested basket by what it holds, such as "4 files from Family photos" or the name of its only file, and SHALL show its dates in words. The id and the basket file SHALL stay available on its page.

#### Scenario: Files of one collection
- **WHEN** a request holds 4 files of the collection Family photos
- **THEN** its page is titled "4 files from Family photos"

### Requirement: Page of a request
Each requested basket SHALL have its own page with each file's state, and a button that checks the status with S3.

#### Scenario: Check now
- **WHEN** the user presses "Check with S3 now" and S3 has restored every file
- **THEN** the page shows every file as ready

### Requirement: Steps of a request
The page of a request SHALL show four steps, Requested, Restoring, Ready and Downloaded, with the time it should be ready or until when it can be downloaded, and one thing to do next. Each file SHALL count once, at its furthest step: a file downloaded and verified stays downloaded after its restored copy ends. The Restore page SHALL show requests that are ready to download first.

#### Scenario: Ready
- **WHEN** S3 has restored every file
- **THEN** the page marks Ready, says until when, and offers the download

#### Scenario: Copy ended after the download
- **WHEN** every file was downloaded and verified and the restored copies end
- **THEN** the page still says that all files are downloaded

### Requirement: Restore again
When restored copies ended before they were downloaded, or S3 refused to restore files, the page of the request SHALL offer to put those files back in the open basket. This SHALL request nothing.

#### Scenario: Copy ended
- **WHEN** the restored copies of 2 files ended and the user presses the button
- **THEN** the 2 files are in the open basket, the Restore page shows the price, and nothing is requested

## MODIFIED Requirements

### Requirement: Confirmation before a request
Requests cost money, so the command line SHALL show the estimate and ask for confirmation before any restore request, and SHALL accept `--yes` to skip the question. The web page SHALL show the estimate, and the button that sends the request SHALL name its price; pressing it is the confirmation. Without a sign-in nothing SHALL be requested.

#### Scenario: User says no
- **WHEN** the user answers no to the question
- **THEN** no basket file is written and no restore is requested

#### Scenario: Button on the page
- **WHEN** the estimate for Bulk is $0.42
- **THEN** the button for Bulk reads "Request restore for $0.42"

### Requirement: Restore page
The local web server SHALL serve a Restore page with the open basket (files with their pictures, total size, remove buttons, empty button), the number of days to keep the copy, and for Bulk and Standard the time the files should be ready, the estimated cost with its parts, and a request button. It SHALL list the requested baskets with their recorded state. Every form SHALL carry the CSRF token.

#### Scenario: Request from the page
- **WHEN** the user presses the Bulk button for a basket of 2 files on the Restore page
- **THEN** both files are requested and the browser is sent to the page of that basket

#### Scenario: Form without token
- **WHEN** a form is sent without the CSRF token
- **THEN** it is refused and nothing changes
