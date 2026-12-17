# Spec Delta

## ADDED Requirements

### Requirement: Bucket names visible in the console
Both `IceDepotUser` and `IceDepotAdmin` SHALL be allowed `s3:ListAllMyBuckets`, so the S3 console's start page works after switching role. This statement SHALL allow no other action. Because AWS accepts only `"Resource": "*"` for it, it SHALL be the one S3 allow without the `aws:ResourceAccount` condition.

#### Scenario: Console start page
- **WHEN** the template's role policies are read
- **THEN** each role has one statement that allows only `s3:ListAllMyBuckets` on `*`

#### Scenario: Only exception to the same-account condition
- **WHEN** every statement of both roles that allows an `s3:` action is read
- **THEN** all of them except the `s3:ListAllMyBuckets` statement carry `aws:ResourceAccount` equal to the stack's account ID
