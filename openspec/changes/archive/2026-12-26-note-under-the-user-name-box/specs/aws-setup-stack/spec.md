## ADDED Requirements

### Requirement: Note under the user name box
The `UserName` parameter of the template SHALL have a description that says to look at the name before going on, because a browser may fill in another one, and to keep the name in an update, because with another one AWS makes a new user and the person's own stops working.

#### Scenario: AWS's form
- **WHEN** the person fills in AWS's form, to create or to update the stack
- **THEN** the note is part of what AWS shows for the user name
