## ADDED Requirements

### Requirement: Setup form filled in by the browser
The form step to create the setup stack, on the setup page and in `icedepot setup aws`, SHALL say to look at the user name and the password again before going on, because a browser or a password manager can fill them in by itself.

#### Scenario: New setup
- **WHEN** the person reads the form step
- **THEN** it says to look at the user name and the password again before going on

### Requirement: User name kept in an update
The steps to update the stack SHALL have a step just before the submit that says the user name must still be the one the person signs in to IceDepot with, that a browser or a password manager can put another one there, and that with another name AWS makes a new user and the person's own stops working.

#### Scenario: Update
- **WHEN** the person follows the steps to update the stack, in Settings or in `icedepot delete-sign-in`
- **THEN** the step just before the submit says to check that the user name is still theirs, and why

### Requirement: Setup page with a stack that is there
When the stack is found or marked as done, the setup page SHALL say to update it and not to create it again, with the warning about the user name and a link to the update steps of the guide.

#### Scenario: Stack found
- **WHEN** the person opens the setup page and the stack is found
- **THEN** its first part says to update it and not to create it again, and to keep the user name

### Requirement: Putting the user name back
The guide SHALL say how to see that an update changed the user name and how to put it back, and the update steps in Settings SHALL link to it.

#### Scenario: Name already changed
- **WHEN** the person cannot sign in after an update and follows the link in Settings
- **THEN** the guide says how to check the user name of the stack and gives the steps to put it back
