## ADDED Requirements

### Requirement: Archived files cannot be replaced
The template SHALL give the archive bucket a bucket policy with one Deny statement, for every principal (`*`), on `s3:PutObject` for `data/*` and `_manifests/*`, when `s3:ObjectCreationOperation` is true and the request carries no `If-None-Match` header (`Null` on `s3:if-none-match` is true). The policy SHALL grant nothing, so the bucket stays private with all four Block Public Access settings on. Neither IceDepot role SHALL be allowed to change or delete the bucket policy.

#### Scenario: Plain overwrite refused
- **WHEN** any principal sends `PutObject` for a key under `data/` or `_manifests/` without `If-None-Match`
- **THEN** the policy refuses it, whether or not an object is already at the key

#### Scenario: Conditional upload allowed
- **WHEN** IceDepot sends `PutObject` or `CompleteMultipartUpload` under `data/` with `If-None-Match: *`
- **THEN** the policy does not refuse it, and S3 refuses it only if an object is already at the key

#### Scenario: Multipart parts allowed
- **WHEN** IceDepot sends `CreateMultipartUpload` or `UploadPart` under `data/`, which carry no `If-None-Match`
- **THEN** the policy does not refuse them, because `s3:ObjectCreationOperation` is false for them

#### Scenario: Copy into the archive refused
- **WHEN** any principal sends `CopyObject` to a key under `data/` without `If-None-Match`
- **THEN** the policy refuses it

#### Scenario: Bucket files still replaceable
- **WHEN** IceDepot replaces `README.txt` or `icedepot.json` with `If-Match`, or writes under `_thumbs/`, `_catalog/` or `_restores/`
- **THEN** the policy does not refuse it

#### Scenario: Older stack updated
- **WHEN** a stack created from an older template is updated with this template
- **THEN** the bucket policy is added and the bucket is kept

### Requirement: Roles read the bucket policy
Both IceDepot roles SHALL be allowed `s3:GetBucketPolicy` on the archive bucket, in their own account only, so the health check can read it.

#### Scenario: Health check right
- **WHEN** the template's role policies are read
- **THEN** `IceDepotUser` and `IceDepotAdmin` both allow `s3:GetBucketPolicy` on the bucket, with the `aws:ResourceAccount` condition, and neither allows `s3:PutBucketPolicy` or `s3:DeleteBucketPolicy`
