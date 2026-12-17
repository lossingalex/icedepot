# Tasks

## 1. Price data

- [x] 1.1 Add `src/icedepot/core/prices.json` with the us-east-1 rates checked on 2026-12-17, and `load_prices()` in `core/cost.py`; verify with tests in `tests/unit/core/test_cost.py` (bundled file loads with the expected rates, missing key and bad value each fail with the key's name)

## 2. Estimate

- [x] 2.1 Implement `estimate()` (files to upload only, PUT or multipart requests with the upload's part size, checks, one-time cost, storage per month with overhead, 180-day minimum) and `format_money()`; verify with tests for every scenario of `specs/cost-estimate`, including that no network call is made

## 3. Command line

- [x] 3.1 Print the estimate after the plan in `icedepot archive` (dry run and real), with the region line, and add the cost to the confirmation question; verify in `tests/unit/test_cli_archive.py` and `tests/unit/test_cli_archive_upload.py` (estimate printed, none when nothing to upload, other-region line, unreadable settings, question text)
- [x] 3.2 Describe the estimate in `README.md`
- [x] 3.3 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## 4. Review round 1

- [x] 4.1 Rates per region in `prices.json` (six regions, Sydney included), estimate at the bucket's region found as the sign-in finds it (real archive: the connection's region; dry run: `auth.resolve_region` from local settings only), and no amounts for a region without rates; verify with tests (Sydney, AWS CLI region, region without prices, unreadable AWS settings, dry run creates no client)
- [x] 4.2 Count the check before a multipart upload, and state in `design.md` that the batch manifest is left out; verify with the large-file test
- [x] 4.3 Say "Cost estimate not available" in the question when there is no estimate; verify with a CLI test

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
