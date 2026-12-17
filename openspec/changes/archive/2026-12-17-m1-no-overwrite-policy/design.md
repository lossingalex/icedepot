# Design

## Context

S3 conditional writes (`If-None-Match: *`) refuse a write when an object is already at the key. IceDepot uses them on every write. Since 2024-11-25, a bucket policy can require them, with the condition keys `s3:if-none-match`, `s3:if-match` and `s3:ObjectCreationOperation` (AWS documentation, "Enforce conditional writes on Amazon S3 buckets").

## Decisions

### A Deny in the bucket policy, not in the role

A Deny in the bucket policy holds for every principal that reaches the bucket: `IceDepotUser`, `IceDepotAdmin`, other identities of the account and the root user. A Deny in `IceDepotUser` alone would leave admin and other sessions free to replace originals. Admin has no reason to replace an original: the admin delete feature deletes, it does not overwrite. Only the root user (or an account administrator) can change or remove the bucket policy; neither role may (`s3:PutBucketPolicy` is not granted, and a test checks it).

### The statement

```yaml
- Sid: NeverReplaceArchivedFiles
  Effect: Deny
  Principal: "*"
  Action: s3:PutObject
  Resource: [<bucket>/data/*, <bucket>/_manifests/*]
  Condition:
    Bool: { s3:ObjectCreationOperation: "true" }
    "Null": { s3:if-none-match: "true" }
```

This is AWS's documented form (example 2 of the page above, with `if-none-match`). `s3:PutObject` covers `PutObject`, `CopyObject`, `CreateMultipartUpload`, `UploadPart`, `UploadPartCopy` and `CompleteMultipartUpload`. `s3:ObjectCreationOperation` is true only for the calls that create the object (`PutObject`, `CopyObject`, `CompleteMultipartUpload`), so a multipart upload can still start and send its parts, and is checked when it completes. S3 accepts only `*` as the value of `If-None-Match` on a write, so checking that the header is present is enough.

### Which prefixes

`data/` and `_manifests/`: the app writes both once and never replaces them. `README.txt` and `icedepot.json` are replaced on purpose with `If-Match`. `_thumbs/` objects are never replaced by the app either, but they can be made again from the original, so a future "redo thumbnails" stays possible. `_catalog/` and `_restores/` are deleted and rewritten by design.

### Testing without a real account

moto does not evaluate policy conditions: with this policy it refuses every matching `PutObject`, with or without the header. So the tests:

1. read the policy from the template;
2. evaluate it with a small evaluator in the test (Deny statements, `Bool`, `Null` and `StringEquals`, resource wildcards), the same way S3 does for these keys;
3. capture the requests the app sends through botocore's `before-send` event (operation, key, `If-None-Match` header) while the real core functions run against moto without the policy, and check that none would be refused, and that a plain overwrite, a multipart upload completed without the header, and a copy would be.

### Existing stacks

CloudFormation adds the new `AWS::S3::BucketPolicy` resource on a stack update with the new template. The bucket itself is not replaced. The health check tells people who have not updated.

## Risks

- If a real S3 region evaluated the keys differently, uploads could fail with AccessDenied. That is loud and safe: nothing is lost, the files stay local and are listed as not archived. The maintainer checks once on a real account.
- `CopyObject` into `data/` is refused for everyone, including admin. No feature uses it today.
