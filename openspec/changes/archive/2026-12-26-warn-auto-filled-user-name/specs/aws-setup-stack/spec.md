## ADDED Requirements

### Requirement: Setup form filled in by the browser
The form step to create the setup stack, on the setup page and in `icedepot setup aws`, SHALL say to look at the user name and the password again before going on, because a browser or a password manager can fill them in by itself.

#### Scenario: New setup
- **WHEN** the person reads the form step
- **THEN** it says to look at the user name and the password again before going on

### Requirement: User name kept in an update
The steps to update the stack SHALL have a step just before the submit that says the user name must still be the one the person signs in to IceDepot with, that a browser or a password manager can put another one there, and that with another name AWS makes a new user and the person's own stops working. The submit step SHALL say what AWS's last page must show next to the user name.

#### Scenario: Update
- **WHEN** the person follows the steps to update the stack, in Settings or in `icedepot delete-sign-in`
- **THEN** the step just before the submit says to check that the user name is still theirs, and why, and the submit step says to look at it once more on AWS's last page

### Requirement: Setup page with a stack that is there
When the stack is found or marked as done, the setup page SHALL say to update it and not to create it again, with the warning about the user name and a link to the update steps of the guide. `icedepot setup aws` SHALL say the same in one line, with the link.

#### Scenario: Stack found
- **WHEN** the person opens the setup page and the stack is found
- **THEN** its first part says to update it and not to create it again, and to keep the user name

### Requirement: Putting the user name back
The guide SHALL say how to see that an update changed the user name and how to put it back, and that a new password or MFA device for the old user does not help.

#### Scenario: Name already changed
- **WHEN** AWS refuses the person's password or code after an update
- **THEN** the guide says how to check the user name of the stack and gives the steps to put it back

### Requirement: Way to the repair where the person is stuck
The update steps in Settings, the sign-in page while it waits and after a sign-in that did not work, the message for a user without the setup, and the setup page when the stack is not found SHALL link to the part of the guide that puts the user name back.

#### Scenario: AWS refuses the sign-in
- **WHEN** the sign-in page waits for AWS's page, nobody signed in, or the sign-in did not work
- **THEN** it links to the part of the guide

#### Scenario: Setup not found
- **WHEN** the person is signed in as a user who may not use the setup
- **THEN** the overview and `icedepot status` give the link, and the setup page also says not to create the stack again if IceDepot worked in this account before

### Requirement: Sign-in without rights explained
When AWS does not renew a sign-in because the user has no right to sign in this way any more, IceDepot SHALL say so in plain words instead of naming the error, with the link to the part of the guide on the overview.

#### Scenario: Rights taken away by an update
- **WHEN** an update of the stack took the rights of the signed-in user away and the sign-in cannot be renewed
- **THEN** the overview says that AWS does not let this user sign in to IceDepot any more, and links to the guide
