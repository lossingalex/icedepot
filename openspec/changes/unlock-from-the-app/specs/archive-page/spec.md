## ADDED Requirements

### Requirement: Lock of a run that is over
When a page run could not give its archive lock back, its page SHALL say that the archive is still locked and SHALL link to the unlock page.

#### Scenario: Release refused
- **WHEN** an upload ends and S3 refuses to write `icedepot.json`
- **THEN** the run page shows what was archived, says that the lock is still there, and links to the unlock page

## MODIFIED Requirements

### Requirement: Checks before uploading from the page
Before uploading, the page run SHALL check, as `icedepot archive` does, that the user is signed in through the IceDepot role, that the bucket health check finds no problem, and that no other computer holds the archive lock. It SHALL also check that the plan was made for the bucket of that sign-in. When a check fails it SHALL say why and upload nothing.

#### Scenario: Not signed in
- **WHEN** the user confirms a plan without an AWS sign-in
- **THEN** the page says how to sign in and nothing is uploaded

#### Scenario: Bucket locked by another computer
- **WHEN** another computer holds the archive lock
- **THEN** the page names that computer, links to the unlock page for a lock left behind, and nothing is uploaded

#### Scenario: Plan made for another bucket
- **WHEN** the plan was made for one bucket and the sign-in at upload uses another
- **THEN** the page names both buckets, says to plan the folder again, and nothing is uploaded
