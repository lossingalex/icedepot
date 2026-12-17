# Proposal

## Why

In the maintainer's real-account test (2026-12-17), the S3 console showed, for both `IceDepotUser` and `IceDepotAdmin`: "You don't have permissions to list buckets. After you or your AWS administrator has updated your permissions to allow the s3:ListAllMyBuckets action, refresh this page." Neither role has `s3:ListAllMyBuckets`, so the S3 start page is refused, and `docs/aws-access.md`'s console steps are hard to follow. AWS's own advice for one-bucket access without that action is to open the bucket only by a direct link, which is easy to get wrong for a non-technical person.

## What Changes

- Add `s3:ListAllMyBuckets` to both roles, in its own statement. It is read-only and shows only the names of the buckets in the account, not their contents. It cannot be limited to one bucket (AWS only accepts `"Resource": "*"` for it), so this statement is the one S3 allow without the `aws:ResourceAccount` condition; the action only ever lists the caller's own account.
- Nothing else is added: no new read of objects, no write, no delete.
- `docs/aws-access.md`: open **S3** normally and choose the bucket; keep the direct link as a fallback. If some columns or tabs (for example bucket policy or access status) still say "Insufficient permissions", the guide says that is expected.
- `docs/SPEC.md` section 10.1: add "the names of every bucket in the account" to what a leaked access key, or a copied 90-day session file, exposes.
- Existing stacks: update in place (Update, "Replace existing template", keep every parameter). Only the two roles' inline policies change.

## Alternative considered

Keep the roles as they are and rely on the direct link (`https://s3.console.aws.amazon.com/s3/buckets/<bucket>/?region=<region>`). No new permission, but the start page stays an error and a mistyped link looks like a broken setup. For a one-person account, bucket names are not sensitive, so the small addition is worth it.

## Capabilities

### Modified Capabilities

- `aws-setup-stack`: the "Least-privilege roles" requirement lets both roles list the account's bucket names, as the one exception to the same-account condition, and gains a console scenario.

## Impact

- `src/icedepot/aws/icedepot-setup.yaml`: one statement in each role.
- `tests/unit/setup_stack/test_template.py`: test the new statement and the exception.
- `docs/aws-access.md`, `docs/SPEC.md` section 9 (role rows), CHANGELOG.
