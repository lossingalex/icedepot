## ADDED Requirements

### Requirement: Setup as four phases
The setup page SHALL group the setup steps, all of them and in order, into four phases: create the stack, confirm the email, turn on MFA, and sign in on this computer. Each phase SHALL say whether it is done. Phases SHALL be folded, except the first one that is not done. The page SHALL offer to check again, and the `aws login` command with a Copy button.

#### Scenario: Where to go on
- **WHEN** the stack is found and the email is not confirmed yet
- **THEN** the first phase is marked as found and folded, and the second one is open

### Requirement: Honest detection
The page SHALL say "Found" only for what IceDepot checked itself: the stack, MFA on the signed-in user, and the sign-in. The person SHALL be able to mark any other phase as done, and to take that back; the mark is kept in the local settings. What IceDepot looked for and did not find SHALL win over a mark.

#### Scenario: The email
- **WHEN** the person presses "I did this" for the email
- **THEN** the phase says it was marked as done, also after IceDepot starts again

#### Scenario: Mark on another account
- **WHEN** the person marked the stack as created, and then signs in to an account without it
- **THEN** the phase says the stack is not found yet

