## ADDED Requirements

### Requirement: Free plan warning
The setup page and `icedepot setup aws` SHALL warn, before the setup steps, that AWS closes an account on its free plan after 6 months, or sooner when its credits are used up, and deletes everything in it 90 days later, the archive included. They SHALL say to choose the paid plan or to upgrade the account before archiving anything, which accounts this is about (created since 15 July 2025), and that IceDepot cannot see the plan of an account, and give the address of AWS's page about its plans.

#### Scenario: New account
- **WHEN** a person opens the setup page to set up their first archive
- **THEN** the warning is above the first step, with a link to AWS's page about its plans

#### Scenario: On the command line
- **WHEN** the person runs `icedepot setup aws`
- **THEN** the same warning is printed before the steps, and the command still makes no AWS call
