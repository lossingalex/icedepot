## MODIFIED Requirements

### Requirement: Fill the basket by folder, month or search
IceDepot SHALL add in one step every verified file of the current bucket under a folder of the archive (subfolders included), every file of a month of the timeline, or every file a search with its words and filters finds.

#### Scenario: Whole folder
- **WHEN** the user adds the folder `photos/2019`, which holds 3 files and a subfolder with 2 files
- **THEN** the basket holds those 5 files

#### Scenario: Search results
- **WHEN** the user adds the files found by a search for videos of 2019
- **THEN** the basket holds exactly the files that search finds

### Requirement: Restore commands
`icedepot restore` SHALL offer: `add` (keys, `--folder PATH`, `--month YYYY-MM`, or `--search WORDS` with the search filters), `remove` (keys), `clear`, `show` (the basket and its estimate, with `--tier` and `--days`), `request` (`--tier`, `--days`, `--yes`), `status` (one basket or every requested basket; `--offline` shows the recorded status) and `list` (requested baskets). Commands that only change or show the basket SHALL make no AWS call.

#### Scenario: Show without sign-in
- **WHEN** the user runs `icedepot restore show` while not signed in
- **THEN** the basket and its estimate are shown

### Requirement: Named requests
The pages SHALL call a requested basket by what it holds, such as "4 files from Family photos" or the name of its only file, and SHALL show its dates in words. The id and the basket file SHALL stay available on its page.

#### Scenario: Files of one collection
- **WHEN** a request holds 4 files of the folder Family photos
- **THEN** its page is titled "4 files from Family photos"
