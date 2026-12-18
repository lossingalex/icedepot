# Spec Delta

## ADDED Requirements

### Requirement: Delete from the lightbox
The lightbox SHALL have a Delete link to `/delete?id=<object id>`, a page that shows the delete plan and the early-deletion charge with a form. The page SHALL delete only when the form carries the CSRF token and the word `delete` typed in its box, and SHALL show fixed texts only, with error details in the server's log.

#### Scenario: Word not typed
- **WHEN** the form is sent without the word `delete`
- **THEN** the page says nothing was deleted, and nothing is

#### Scenario: Deleted
- **WHEN** the form is sent with the word `delete` and the admin role is available
- **THEN** the file is deleted and the page says so
