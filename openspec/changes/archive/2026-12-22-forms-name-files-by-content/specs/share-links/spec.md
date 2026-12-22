## ADDED Requirements

### Requirement: The link is for the file shown
The form of the share page SHALL carry the key, SHA-256 and size of the file shown, and `POST /share` SHALL make a link only for that file while the catalog still records it with that content in the bucket signed in to. Otherwise no link SHALL be made and the page SHALL say so.

#### Scenario: Sync while the share page is open
- **WHEN** the share page shows `a.jpg`, a sync then gives its catalog id to `b.jpg`, and the form is sent
- **THEN** the link is for `a.jpg`, or no link is made when `a.jpg` is no longer recorded
