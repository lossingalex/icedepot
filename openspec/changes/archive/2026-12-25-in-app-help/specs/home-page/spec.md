## MODIFIED Requirements

### Requirement: Overview content
The first page SHALL be the overview. From the local records, so also when AWS cannot be reached, it SHALL show how many files are archived, their size, what storing them costs a month when the region's prices are known, the number of folders at the top and since when. It SHALL show the installed version, the pre-alpha status ("not ready for real data yet") and the statement that IceDepot never deletes files on the computer, and link to the archive page.

#### Scenario: Signed out with an archive
- **WHEN** the user opens the overview without a sign-in, on a computer whose catalog lists 74 files
- **THEN** the page shows 74 files, their size and monthly cost, and how to sign in

#### Scenario: First start
- **WHEN** nothing is archived and there is no sign-in
- **THEN** the first steps (specs/in-app-help) lead to the setup page, and still shows the version, the pre-alpha status and the statement on local files

#### Scenario: Catalog that cannot be read
- **WHEN** the local catalog cannot be read
- **THEN** the page says so and does not say that nothing is archived
