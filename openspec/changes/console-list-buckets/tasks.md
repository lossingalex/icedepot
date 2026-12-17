# Tasks

## 1. Template

- [ ] 1.1 Add a `ListBucketNames` statement (`s3:ListAllMyBuckets`, `Resource: "*"`) to `IceDepotUser` and `IceDepotAdmin`
- [ ] 1.2 Tests: both roles have it; it is the only S3 allow without `aws:ResourceAccount`; no other action is added; `cfn-lint` clean

## 2. Docs

- [ ] 2.1 `docs/aws-access.md`: open S3 and choose the bucket; direct link (with `?region=`) as a fallback
- [ ] 2.2 `docs/SPEC.md` section 9 role rows; CHANGELOG entry with the in-place update steps

## 3. Verify

- [ ] 3.1 `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Manual real-account test: after updating the stack, both roles open the S3 start page and the bucket in the console
- Archive this change on the same branch before merge
