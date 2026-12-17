# Proposal

## Why

The app writes every archived original with `If-None-Match: *`, so it never replaces one. But the `IceDepotUser` role is allowed `s3:PutObject` on the whole bucket, so anything that holds that role (a script, another tool, a bug, a leaked sign-in) can still replace a file under `data/`. Versioning keeps the old version only 180 days, after which the original is gone for good. S3 can enforce the rule itself: since November 2024 a bucket policy can refuse an upload that does not carry `If-None-Match` (condition key `s3:if-none-match`), and the key `s3:ObjectCreationOperation` exempts the multipart calls that cannot carry the header (`CreateMultipartUpload`, `UploadPart`, `UploadPartCopy`). That answers the reason an earlier decision (SPEC 18, 2026-12-16) gave for not doing this.

## What Changes

- **A bucket policy that refuses replacing archived originals.** The setup stack adds one bucket policy with one Deny statement, for every principal (both roles, other identities of the account, and the root user): `s3:PutObject` on `data/*` and `_manifests/*` is refused when it creates an object (`s3:ObjectCreationOperation` is true: `PutObject`, `CompleteMultipartUpload`, `CopyObject`) and carries no `If-None-Match` header (`Null` on `s3:if-none-match`). With the header, S3 itself refuses the write when an object is already at the key (412). The policy grants nothing, so Block Public Access stays fully on.
- **Which prefixes.** `data/` (the originals) and `_manifests/` (the list of what each run archived, needed to rebuild the catalog) are written once and never replaced by the app. `README.txt` and `icedepot.json` (replaced on purpose, with `If-Match`), `_thumbs/`, `_catalog/` and `_restores/` stay as they are.
- **Copies into these prefixes are refused.** S3 refuses `CopyObject` into a prefix covered by such a policy (403 without the header, 501 with it). IceDepot makes no copy. A later feature that changes the storage class of an original in place would need a policy change, which is what the README already asks people not to do.
- **The app needs no change.** Every upload already sends `If-None-Match: *` on `PutObject` and `CompleteMultipartUpload` (M1 upload and verify), and a test already refuses any S3 write without it. A new test captures the requests the app actually sends (single and multipart uploads, manifest, thumbnail, catalog snapshot, bucket files) and checks each one against the policy from the template.
- **Health check.** A new check, "Archived originals cannot be replaced", reads the bucket policy and reports Warning, with the steps to update the setup stack, when the statement is missing or cannot be read. Both roles may now read the bucket policy (`s3:GetBucketPolicy`). It is a Warning, not a Problem, so an older setup keeps archiving: the app's own writes are already conditional.
- **Existing setups need a stack update.** A stack created from an older template does not get the policy by itself. The person updates the `icedepot` stack in CloudFormation with the new template (Update, "Replace existing template", keep every parameter, tick the IAM acknowledgment, Submit). The README, `docs/aws-access.md` and the changelog say so.
- **Plan change.** `docs/SPEC.md` 9 (bucket row, roles) and the decision log are updated: the 2026-12-16 decision "not by an IAM rule on `If-None-Match`" is replaced.

## Capabilities

### New Capabilities
None.

### Modified Capabilities
- `aws-setup-stack`: the stack adds a bucket policy that refuses replacing objects under `data/` and `_manifests/`; both roles may read the bucket policy.
- `bucket-health`: a new check that the bucket policy is in place.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml`: new `ArchiveBucketPolicy` resource; `s3:GetBucketPolicy` added to both roles.
- `src/icedepot/core/health.py`: new check.
- Tests: template (policy, rights, cfn-lint), a shared test helper `tests/bucket_policy.py`, a request-level check of the app's writes against the policy (moto does not evaluate policy conditions: it refuses every matching request, so the policy is evaluated in the test), health check.
- Docs: `README.md`, `docs/aws-access.md`, `docs/SPEC.md` (9, 18), `CHANGELOG.md`.
- No new dependency. No cost: a bucket policy is free.
- Not tried on a real account: the maintainer checks once that an upload through IceDepot works after the stack update, and that `aws s3 cp` of a file onto an existing key under `data/` is refused (AccessDenied).
- Safety rules 1 to 5 hold; this change makes rule 3 enforced by S3 for every principal, not only by the app.
