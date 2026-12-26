# delete-sign-in Specification

## Purpose

Defines how old a sign-in with MFA may be for deleting from the archive: the times to choose from, where the choice is kept, what a change needs, and what the person is told about the risk of a longer time.

## Requirements

### Requirement: Choose how long a sign-in can delete
The person SHALL choose how old their sign-in with MFA may be for a delete from the archive: 1 day, 3, 7, 14 or 30 days, or as long as the sign-in lasts. Without a choice it SHALL be 1 day. The choice SHALL be kept in the AWS account, on the person's own IAM user, so it counts on every computer, and AWS SHALL enforce it, also outside IceDepot. It SHALL change nothing for archiving, browsing and restoring.

#### Scenario: Nothing chosen
- **WHEN** the person never chose and signed in with MFA 25 hours ago
- **THEN** AWS refuses the delete

#### Scenario: Seven days
- **WHEN** the person chose 7 days and signed in with MFA 6 days ago
- **THEN** the delete goes on after the usual confirmation

#### Scenario: As long as signed in
- **WHEN** the person chose "as long as you are signed in" and signed in without MFA
- **THEN** AWS refuses the delete

### Requirement: A change needs a new sign-in
AWS SHALL accept a change of the choice only in a sign-in with MFA from the last 15 minutes. When it refuses, IceDepot SHALL say that nothing was changed, to sign in again with the code and save within 15 minutes, and SHALL lead to the sign-in.

#### Scenario: Signed in yesterday
- **WHEN** the person chooses 30 days with a sign-in from yesterday
- **THEN** the choice stays as it was, and the page asks for a new sign-in

#### Scenario: Copied sign-in
- **WHEN** a copy of a sign-in made more than 15 minutes ago tries to make the time longer
- **THEN** AWS refuses it

### Requirement: Clear about the limit
IceDepot SHALL show the choice that applies now, and SHALL say when the sign-in itself ends sooner. It SHALL say that with a longer time somebody who has the computer or a copy of the sign-in can delete the archive for longer. A delete that AWS refuses SHALL name the limit that applies.

#### Scenario: The sign-in ends first
- **WHEN** the choice is 7 days and sign-ins of the user last 12 hours
- **THEN** the page says that the sign-in itself ends after 12 hours

#### Scenario: Refused delete
- **WHEN** the choice is 7 days and AWS refuses the delete
- **THEN** the message says that a sign-in with MFA in the last 7 days is needed

### Requirement: Setup older than the choice
When the setup stack was made before there was a choice, IceDepot SHALL say that the limit is 12 hours and give the steps to update the stack, with the template to download, and SHALL offer no choice until then.

#### Scenario: Old stack
- **WHEN** the person opens the setting with a stack that does not know it
- **THEN** it says 12 hours and shows the steps, and nothing is changed in AWS
