## ADDED Requirements

### Requirement: Archive in another region
When the expected bucket is missing or refused, IceDepot SHALL look for `icedepot-<account>-<region>` in the account's list of bucket names. When one is in another region and none in the expected one, the bucket check SHALL report Problem, name both regions, say where the expected region comes from, and give the command that saves the right one. When the names cannot be listed, the check SHALL report as it does without them.

#### Scenario: Default region differs from the stack's region
- **WHEN** the setup stack is in `eu-west-1`, no region is saved, and the AWS settings name `ap-southeast-2`
- **THEN** the check reports Problem, says the archive is in `eu-west-1` but IceDepot looks in `ap-southeast-2`, and gives `icedepot setup aws --region eu-west-1`

#### Scenario: No archive bucket anywhere
- **WHEN** the account has no archive bucket
- **THEN** the check says to deploy the setup stack

#### Scenario: Bucket names not allowed
- **WHEN** the bucket is refused and listing bucket names is denied
- **THEN** the check reports Warning with "access denied", and the other checks still run
