# Spec Delta

## MODIFIED Requirements

### Requirement: Least-privilege roles
The template SHALL create `IceDepotUser` (List, Get, Head, Put and RestoreObject on the bucket; no `DeleteObject` on `data/`) and `IceDepotAdmin` (user rights plus delete and bucket configuration), both assumable by the everyday IAM user and other identities in the account. Both SHALL list the account's bucket names (`s3:ListAllMyBuckets`). Every other S3 permission of both roles and of the restore function SHALL hold only for a bucket in the stack's own account (`aws:ResourceAccount`).

#### Scenario: Only this account's bucket
- **WHEN** the template's policies are read
- **THEN** every statement that allows an `s3:` action carries the condition `aws:ResourceAccount` equal to the stack's account ID, except the one statement per role that allows only `s3:ListAllMyBuckets` on `*` (AWS accepts no other resource for it)

#### Scenario: Everyday role cannot delete originals
- **WHEN** the template's policies are read
- **THEN** no statement of `IceDepotUser` allows `s3:DeleteObject` or `s3:DeleteObjectVersion` on `data/`

#### Scenario: Console bucket list
- **WHEN** the template's role policies are read
- **THEN** each role has one statement, named `ListBucketNames`, that allows only `s3:ListAllMyBuckets` on `*`, so the S3 console's "General purpose buckets" page works after switching role
