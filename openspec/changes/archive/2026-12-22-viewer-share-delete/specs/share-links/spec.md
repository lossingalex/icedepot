## ADDED Requirements

### Requirement: Share from the viewer
The viewer and the page of a file SHALL have a Share link. In the viewer the same form SHALL open over the file shown, with the same checks.

#### Scenario: Close the form
- **WHEN** the user makes a link in the viewer and closes the form
- **THEN** the viewer still shows the same file

## MODIFIED Requirements

### Requirement: Share page
The local web app SHALL serve `GET /share?id=<object id>` with the file's name and key and a form (CSRF token) to choose its preview (offered only when it has one) or the file itself, and 1 to 12 hours. The preview SHALL be chosen first unless the local restore records say the restored copy is ready. `POST /share` SHALL make the link and show it once with its end time, a Copy button and the cost reminder. Errors SHALL be shown as fixed texts, with their details in the server's log only.

#### Scenario: Make a link on the page
- **WHEN** the form is sent for a restored file
- **THEN** the page shows the link, when it ends and the cost reminder

#### Scenario: Error text
- **WHEN** the preview is missing from the bucket
- **THEN** the page says the file is not in the bucket signed in to, and the key and AWS details go to the log only

#### Scenario: Archived file with a preview
- **WHEN** the user shares a photo that is not restored
- **THEN** the preview is chosen, and the page says the file itself must be restored first
