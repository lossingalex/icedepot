# Tasks

## 1. Setup stack

- [x] 1.1 Add `ArchiveBucketPolicy` (Deny `s3:PutObject` on `data/*` and `_manifests/*` when `s3:ObjectCreationOperation` is true and `s3:if-none-match` is missing) and `s3:GetBucketPolicy` to both roles in `icedepot-setup.yaml`; verify with cfn-lint and `tests/unit/setup_stack/test_template.py`
- [x] 1.2 Evaluate the policy against the requests the app really sends (captured from the core functions running on moto) and against plain overwrites, multipart without the header and copies, in `tests/unit/setup_stack/test_no_overwrite_policy.py`
- [x] 1.3 Keep the moto deploy test working with the new resource (moto skips `AWS::S3::BucketPolicy` in CloudFormation, so the update of an older stack is checked on a real account)

## 2. Health check

- [x] 2.1 Add the "Archived originals cannot be replaced" check to `core/health.py` (OK, missing, wrong statement, denied); verify in `tests/unit/core/test_health.py`

## 3. Docs

- [x] 3.1 Update `README.md` (note for older setups), `docs/aws-access.md` (bucket table, roles table), `docs/SPEC.md` (9 and the decision log) and `CHANGELOG.md`
- [x] 3.2 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass
