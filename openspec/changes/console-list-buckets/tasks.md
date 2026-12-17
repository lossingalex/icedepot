# Tasks

## 1. Template

- [ ] 1.1 Add a `ListBucketNames` statement (`s3:ListAllMyBuckets`, `Resource: "*"`) to `IceDepotUser` and `IceDepotAdmin`
- [ ] 1.2 Tests: both roles have it; `test_every_s3_allow_is_limited_to_this_account` skips only the `ListBucketNames` statement by name; no other action is added; `cfn-lint` clean

## 2. Docs

- [ ] 2.1 `docs/aws-access.md`: open S3 and choose the bucket; direct link (with `?region=`) as a fallback
- [ ] 2.2 `docs/SPEC.md` section 9 role rows, and section 10.1: bucket names added to the leaked-key and copied-session exposure lists; CHANGELOG entry with the in-place update steps
- [ ] 2.3 `docs/aws-access.md`: "Insufficient permissions" on some columns or tabs is expected, if the manual test shows it

## 3. Verify

- [ ] 3.1 `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Manual real-account test: after updating the stack, both roles open the "General purpose buckets" page and the bucket; note any column or tab that still says "Insufficient permissions"
- Archive this change on the same branch before merge
