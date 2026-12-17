## MODIFIED Requirements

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

## ADDED Requirements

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
