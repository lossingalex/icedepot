# bucket-health Specification

## Purpose

Defines the bucket health check: which settings of the archive bucket IceDepot checks, how each result is reported, and where the person sees it.

## Requirements

### Requirement: Health checks
IceDepot SHALL check that the archive bucket exists in the expected region, that all four Block Public Access settings are on, that default encryption is on, that object ownership is "bucket owner enforced", that versioning is on, that the lifecycle rules from the setup stack are present, that the restore notification is configured, and that the bucket policy refuses replacing archived files. The checks SHALL only read the bucket's configuration and SHALL never change it.

#### Scenario: Healthy bucket
- **WHEN** the bucket was created by the setup stack and is unchanged
- **THEN** every check reports OK

#### Scenario: Public access opened
- **WHEN** any Block Public Access setting is off
- **THEN** that check reports Problem, with one plain sentence on how to turn it back on

#### Scenario: Read only
- **WHEN** the checks run
- **THEN** IceDepot makes no call that changes the bucket or any object

### Requirement: Results
Each check SHALL report OK, Warning or Problem, with a short title and, unless OK, one plain sentence on what to do. A check that cannot run (for example access denied) SHALL report Warning and say why.

#### Scenario: Missing permission
- **WHEN** a check is denied by AWS
- **THEN** it reports Warning with the reason, and the other checks still run

### Requirement: Where results are shown
The health page and `icedepot status` SHALL show every health result, and the overview how many checks pass. `icedepot status` SHALL exit with status 0 when no check reports Problem, and 1 otherwise.

#### Scenario: Status command
- **WHEN** the person runs `icedepot status` with a healthy bucket
- **THEN** every check is listed as OK and the exit status is 0

### Requirement: Overwrite protection check
The check "Archived originals cannot be replaced" SHALL read the bucket policy and report OK when it has a Deny statement on `s3:PutObject` for `data/*` with the condition `Null` `s3:if-none-match` `true`. Otherwise (no policy, statement missing, or the policy cannot be read) it SHALL report Warning with the steps to update the `icedepot` stack, and never Problem, so an older setup can still archive.

#### Scenario: Policy in place
- **WHEN** the bucket has the policy from the setup stack
- **THEN** the check reports OK

#### Scenario: Older setup
- **WHEN** the bucket has no bucket policy
- **THEN** the check reports Warning and says to update the `icedepot` stack with the latest template

#### Scenario: Cannot read the policy
- **WHEN** reading the bucket policy is denied
- **THEN** the check reports Warning, says the setup may be older than this check and how to update it, and the other checks still run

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

### Requirement: Health page
The local web interface SHALL have a health page at `/health` that joins, in this order, the sign-in (user, account, region, MFA, sign-in duration), the bucket checks, the catalog sync and the audit, with a button to check again. It SHALL open without waiting for AWS, and fill in the sign-in and the bucket checks as their answers come, as the overview does. The button to check again SHALL always ask AWS. Without a usable sign-in it SHALL say what to do instead.

#### Scenario: Everything in one place
- **WHEN** the person is signed in and opens `/health`
- **THEN** the page shows who is signed in, every bucket check, the catalog sync with its button and the audit with its button

#### Scenario: Slow connection
- **WHEN** the person opens `/health` and AWS has not answered yet
- **THEN** the page shows the catalog and the last audit, and says that the sign-in and the bucket are being checked

#### Scenario: Not signed in
- **WHEN** no session is found
- **THEN** the page shows the `aws login` command and a link to the setup page, and no check

### Requirement: Checks at the same time
Once the bucket is found in the expected region, the other checks SHALL be asked at the same time. Their results SHALL keep their order, and a check that fails SHALL not stop the others.

#### Scenario: One check denied
- **WHEN** AWS denies one of the checks
- **THEN** that one reports Warning, and the others give their result in the usual order
