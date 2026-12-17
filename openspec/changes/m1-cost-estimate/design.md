# Design

## Context

See proposal.md for why. What exists: `plan.build_plan` gives each hashed file an action, and `ArchivePlan.with_action(Action.UPLOAD)` lists the files to upload with their size. `storage.upload` sends a file in one PUT when it fits in one part (`part_size_for(size)`: 64 MiB, or larger so a file stays within 10,000 parts), otherwise as a multipart upload, then checks it with HeadObject. The CLI prints the plan in `_hash_and_plan`, used by both the dry run and the real archive, and asks in `_confirm`. The local settings (`config.toml`) hold the bucket's region.

## Goals / Non-Goals

**Goals:**
- An estimate a person can trust before saying yes: never lower than the real bill for what it covers, and clear about what it leaves out.
- Rates in one dated file, easy to re-check before a release.

**Non-Goals:**
- Exact billing. The estimate assumes each file uploads once; a file sent again after a stop adds its requests again (a few cents per 10,000 files).
- Rates for every region. The file covers six regions; others get no estimate (decision 5).

## Decisions

**1. Data file `src/icedepot/core/prices.json`**, read with `importlib.resources`, like the setup template. JSON needs no new dependency. Rates are strings in the file and parsed with `decimal.Decimal`, so $0.00099 stays exact. Shared entries (date, source, currency, overhead, minimum days) sit at the top; each region's rates sit under `regions.<code>` with its name. A loader checks every expected key and raises `PriceError` naming a missing or bad one (with the region); a test loads the bundled file, so a broken file fails CI rather than a user's run. Rates checked on 2026-12-17 from the AWS Price List API (`AmazonS3` and `AmazonS3GlacierDeepArchive` offers per region, published 2026-12-14 and 2026-12-10), per GB-month for storage and per 1,000 requests:

| Region | Deep Archive | S3 Standard (first 50 TB) | PutObject, CompleteMultipartUpload | InitiateMultipartUpload, UploadPart | GET and other (HeadObject) |
|---|---|---|---|---|---|
| us-east-1 US East (N. Virginia) | 0.00099 | 0.023 | 0.05 | 0.005 | 0.0004 |
| us-west-2 US West (Oregon) | 0.00099 | 0.023 | 0.05 | 0.005 | 0.0004 |
| eu-west-1 Europe (Ireland) | 0.00099 | 0.023 | 0.055 | 0.005 | 0.0004 |
| eu-central-1 Europe (Frankfurt) | 0.0018 | 0.0245 | 0.06 | 0.0054 | 0.00043 |
| ap-southeast-1 Asia Pacific (Singapore) | 0.002 | 0.025 | 0.06 | 0.005 | 0.0004 |
| ap-southeast-2 Asia Pacific (Sydney) | 0.002 | 0.025 | 0.06 | 0.0055 | 0.00044 |

40 KB overhead per archived object: 8 KB at S3 Standard, 32 KB at Deep Archive (S3 pricing page). 180 days minimum.

The Price List also has a "compute checksum" fee for Deep Archive ($0.004 per GB); it belongs to S3 Batch Operations' checksum job, not to uploads with a checksum, so it is not used.

**2. `core/cost.py`** has `Prices`, `load_prices()`, `Estimate` and `estimate(plan, prices, part_size=PART_SIZE)`. The request count per file uses `storage.needs_parts` and `storage.part_size_for`, the same tests as the upload, so the estimate follows the upload if the part size ever changes. Checks follow `archive.py`: one HeadObject after every upload and one before a multipart upload (to avoid sending a large file to a taken key). Empty files are uploaded with a PUT and counted. Left out on purpose: the batch manifest each run writes to `_manifests/` (one S3 Standard PUT and a few KB, well under a hundredth of a cent), and a HeadObject repeated after a rename. `Estimate` holds the file count, bytes, each request count, `upload` (one-time), `per_month` and `minimum` (per month × 180 / 30), all `Decimal`, unrounded.

**3. Units.** Bytes to GB with 10^9, the same decimal units the CLI shows; AWS bills a GB as 2^30 bytes, so the estimate is up to 7% high, never low. The overhead uses 1 KB = 1,024 bytes as AWS states it.

**4. Display.** `format_money(amount)` rounds up to the cent (`ROUND_CEILING`) and shows "under $0.01" for amounts above zero and below a cent, "$0.00" for zero. Rounding up keeps the shown figure at or above the computed one.

**5. Region.** The estimate uses the bucket's region, found as the sign-in finds it (`auth.resolve_region`: IceDepot's settings, then the AWS CLI's saved region, then us-east-1). The real archive takes `ready.connection.region`. The dry run calls `auth.resolve_region(settings, boto3.Session())`: a session only reads local AWS settings; no client is created and no credentials are read, which the dry-run test checks. Unreadable IceDepot or AWS settings fall back down that order rather than stopping the dry run. When the data file has no rates for the region, no amount is shown: showing US East dollars for a dearer region would be too low. The message says so and that the bill is likely higher than in US East (N. Virginia), one of the cheapest regions.

**6. CLI.** `_print_estimate(plan, region, part_size)` prints after the plan when there are files to upload, so the dry run and the real archive show the same thing; it returns the estimate for `_confirm`, which adds "Estimated cost: $X once, then $Y a month." to the question, or "Cost estimate not available." when there is none (no rates for the region, or the data file cannot be read). Output:

```
Cost estimate (US East (N. Virginia), us-east-1; prices checked 2026-12-17):
  Upload, once: $0.06 (1,000 upload requests, 1,000 checks).
  Storage: $0.01 a month.
  Least storage charge, as Deep Archive bills each file for 180 days: $0.04.
  Thumbnails are not made yet, so they are not included.
```

## Risks / Trade-offs

- [Prices change] → One dated file; SPEC section 20 asks to re-check before each release.
- [Bucket in a region the file does not cover] → No amounts, and a message that the bill is likely higher; more regions can be added to the same file.
- [Repeated uploads after stops are not counted] → Small, and the run summary already says what was uploaded.
