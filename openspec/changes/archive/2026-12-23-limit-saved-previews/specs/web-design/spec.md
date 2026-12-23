## MODIFIED Requirements

### Requirement: The same frame on every page
Every page SHALL show navigation to Overview, Library, Folders, Archive, Restore, Health and Settings, SHALL mark the place the page belongs to, and SHALL offer a link that skips to the content. On a screen up to 700 px wide, Library, Folders, Archive and Restore SHALL be tabs at the bottom, and Overview, Health and Settings SHALL be reachable from the top bar.

#### Scenario: Where am I
- **WHEN** the user opens the folder view
- **THEN** the page shows the seven places and marks Folders as the current one

#### Scenario: Share and delete
- **WHEN** the user opens the share or the delete page of a file
- **THEN** Library is marked, since those pages start from it
