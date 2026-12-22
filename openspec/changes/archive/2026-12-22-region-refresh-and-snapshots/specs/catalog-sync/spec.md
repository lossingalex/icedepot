## ADDED Requirements

### Requirement: Home page follows a running sync
While a sync runs, the home page SHALL reload itself every few seconds without JavaScript, and SHALL stop once the sync has ended.

#### Scenario: Sync ends
- **WHEN** the home page is open while a sync runs, and the sync ends
- **THEN** the page shows the result of the sync without the user reloading it, and no longer reloads itself
