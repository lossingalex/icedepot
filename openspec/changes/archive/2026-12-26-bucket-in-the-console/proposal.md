# Proposal

## Why

Signed in to the AWS console as the IceDepot user, Alex saw "Insufficient permissions to list objects" and had to switch to `IceDepotUser` first. Alex asked to see the bucket without switching role (2026-12-26).

## What Changes

- The IceDepot user may list the bucket and the names of the account's buckets. The S3 console then shows the folders and files.
- It is to look only. Opening, uploading, restoring and deleting still go through the roles.

## Decisions

- **The three rights the console needs, and no more:** `s3:ListAllMyBuckets` (AWS accepts it for all buckets only), `s3:ListBucket` and `s3:GetBucketLocation` on this bucket. No `s3:GetObject`.
- **No gain for a stolen sign-in** (full audit, H1): the user can already switch to `IceDepotUser` without MFA, and that role may do all of this and more.
- **A policy of its own,** because the user's inline policy has no room left (AWS takes 2,048 characters).
- **In the same release as `choose-delete-sign-in`,** so the stack is updated once.

## Impact

- The setup stack, `docs/aws-access.md`, CHANGELOG, `docs/SPEC.md` 9 and 27. No change in the app, no new dependency.
