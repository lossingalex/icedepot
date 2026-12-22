# aws-setup-stack Delta

## MODIFIED Requirements

### Requirement: Setup as four phases
The setup page SHALL group the setup steps, all of them and in order, into four phases: create the stack, confirm the email, turn on MFA, and sign in on this computer. Each phase SHALL say whether it is done. Phases SHALL be folded, except the first one that is not done. The page SHALL offer to check again, and the button that leads to the sign-in page.

#### Scenario: Where to go on
- **WHEN** the stack is found and the email is not confirmed yet
- **THEN** the first phase is marked as found and folded, and the second one is open
