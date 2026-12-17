# Design

## Context

See proposal.md for why. What exists: `plan.build_plan` gives each hashed file an action, and `ArchivePlan.with_action(Action.UPLOAD)` lists the files to upload with their size. `storage.upload` sends a file in one PUT when it fits in one part (`part_size_for(size)`: 64 MiB, or larger so a file stays within 10,000 parts), otherwise as a multipart upload, then checks it with HeadObject. The CLI prints the plan in `_hash_and_plan`, used by both the dry run and the real archive, and asks in `_confirm`. The local settings (`config.toml`) hold the bucket's region.

## Goals / Non-Goals

**Goals:**
- An estimate a person can trust before saying yes: never lower than the real bill for what it covers, and clear about what it leaves out.
- Rates in one dated file, easy to re-check before a release.

**Non-Goals:**
- Exact billing. The estimate assumes each file uploads once; a file sent again after a stop adds its requests again (a few cents per 10,000 files).
- Rates for every region.

## Decisions

**1. Data file `src/icedepot/core/prices.json`**, read with `importlib.resources`, like the setup template. JSON needs no new dependency. Rates are strings in the file and parsed with `decimal.Decimal`, so $0.00099 stays exact. A loader checks every expected key and raises `PriceError` naming a missing or bad one; a test loads the bundled file, so a broken file fails CI rather than a user's run. Rates checked on 2026-12-17 from the AWS Price List API (`AmazonS3` and `AmazonS3GlacierDeepArchive` offers, us-east-1, published 2026-12-14 and 2026-12-10):
- Deep Archive storage $0.00099 per GB-month; S3 Standard $0.023 per GB-month (first 50 TB).
- Deep Archive PutObject and CompleteMultipartUpload $0.05 per 1,000; InitiateMultipartUpload and UploadPart $0.005 per 1,000.
- Deep Archive "GET and all other requests" $0.0004 per 1,000 (HeadObject).
- 40 KB overhead per archived object: 8 KB at S3 Standard, 32 KB at Deep Archive (S3 pricing page). 180 days minimum.

The Price List also has a "compute checksum" fee for Deep Archive ($0.004 per GB); it belongs to S3 Batch Operations' checksum job, not to uploads with a checksum, so it is not used.

**2. `core/cost.py`** has `Prices`, `load_prices()`, `Estimate` and `estimate(plan, prices, part_size=PART_SIZE)`. The request count per file uses `storage.part_size_for(size, part_size)` and the same "fits in one part" test as `storage.upload` (`size <= part`), so the estimate follows the upload if the part size ever changes. Empty files are uploaded with a PUT and counted. `Estimate` holds the file count, bytes, each request count, `upload` (one-time), `per_month` and `minimum` (per month × 180 / 30), all `Decimal`, unrounded.

**3. Units.** Bytes to GB with 10^9, the same decimal units the CLI shows; AWS bills a GB as 2^30 bytes, so the estimate is up to 7% high, never low. The overhead uses 1 KB = 1,024 bytes as AWS states it.

**4. Display.** `format_money(amount)` rounds up to the cent (`ROUND_CEILING`) and shows "under $0.01" for amounts above zero and below a cent, "$0.00" for zero. Rounding up keeps the shown figure at or above the computed one.

**5. CLI.** `_hash_and_plan` prints the estimate after the plan when there are files to upload, so the dry run and the real archive show the same thing; it returns the estimate for `_confirm`, which adds "Estimated cost: $X once, then $Y a month." to the question. Output:

```
Cost estimate (US East (N. Virginia) prices, checked 2026-12-17):
  Upload, once: $0.06 (1,000 upload requests, 1,000 checks).
  Storage: $0.01 a month.
  Least storage charge, as Deep Archive bills each file for 180 days: $0.04.
  Thumbnails are not made yet, so they are not included.
```

The region comes from `config.load().region`. When it is set and differs from the prices' region, a line says "Your bucket is in ap-southeast-1, where prices may differ." A settings file that cannot be read only drops that line: the dry run must not fail over the estimate.

## Risks / Trade-offs

- [Prices change] → One dated file; SPEC section 20 asks to re-check before each release.
- [Bucket in another region] → The line warns; per-region rates can be added to the same file later.
- [Repeated uploads after stops are not counted] → Small, and the run summary already says what was uploaded.
