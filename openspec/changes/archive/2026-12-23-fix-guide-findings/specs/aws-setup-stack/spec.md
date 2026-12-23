## ADDED Requirements

### Requirement: Free plan warning
The setup page and `icedepot setup aws` SHALL warn, before the setup steps, that AWS closes an account on its free plan after 6 months, or sooner when its credits are used up, and deletes everything in it 90 days later, the archive included. They SHALL say where the root user sees that an account is on this plan, to upgrade such an account before archiving anything, and that accounts created before 15 July 2025 have no free plan. They SHALL give the address of AWS's page about its plans.

#### Scenario: Account on the free plan
- **WHEN** a person whose account is on the free plan opens the setup page
- **THEN** the warning above the first step says how to see it, and to upgrade before archiving

#### Scenario: On the command line
- **WHEN** the person runs `icedepot setup aws`
- **THEN** the warning is printed before the steps, and the command still makes no AWS call

### Requirement: Which AWS sign-up to use
The setup page and `icedepot setup aws` SHALL tell a person without an AWS account, before the setup steps and until the setup is done, to use the sign-up that AWS calls "Sign up for AWS (advanced)" and to choose the paid plan there, and that the setup does not work in an account made with AWS's newer, shorter sign-up. They SHALL give the address of AWS's steps for it.

#### Scenario: No account yet
- **WHEN** a person without an AWS account opens the setup page
- **THEN** it names the sign-up to use, and links to AWS's steps
