# Proposal

## Why

`icedepot archive` now uploads, verifies and reports, but the user confirms an upload knowing only the number and size of the files. `docs/SPEC.md` asks for an upload cost and size preview before starting, with request fees and the 180-day minimum (4.1, 5.1 step 4, 11), and section 20 asks for the rates to live in one data file with the date they were checked. The catalog piece carried this to "the cost piece", which is this change.

## What Changes

- New price data file bundled with the app: the S3 rates the estimate uses, the region they are for, where they came from and the date they were checked (2026-12-17, from the AWS Price List API for US East (N. Virginia)).
- New core estimate for an archive plan, read-only, with no network call:
  - one-time upload requests: one PUT per file that fits in one part, and for larger files one start, one request per 64 MiB part (or larger parts for very large files, as the upload does) and one finish, plus one check (HeadObject) per file;
  - storage added per month: the bytes in Deep Archive, plus AWS's 40 KB overhead per archived object (8 KB at the S3 Standard rate, 32 KB at the Deep Archive rate);
  - the least these files will cost in storage, because Deep Archive bills each file for at least 180 days.
- `icedepot archive FOLDER --dry-run` and `icedepot archive FOLDER` print the estimate after the plan when there are files to upload, with the region and date of the prices. When the bucket's region (from the local settings) is not the region of the prices, a line says the bucket's region may cost more or less.
- The confirmation question names the estimated one-time cost and cost per month, next to the 180-day reminder it already gives.

## Not in this piece

- Thumbnails and previews are not uploaded yet, so they are not in the estimate; the thumbnail piece adds their bytes. The catalog snapshot (a few MB in S3 Standard) is left out too.
- Prices for other regions. One region's rates for now; a line warns when the bucket is elsewhere.
- Restore estimates (M3), the cost dashboard (after 1.0), and fees outside an archive run (AWS Budget, CloudTrail and similar from the setup stack).
- A web page for the estimate, which comes with the archive web page.

## Capabilities

### New Capabilities
- `cost-estimate`: the price data file and the estimate of what an archive plan costs in requests and storage.

### Modified Capabilities
- `command-line`: the archive dry run and the archive command print the estimate, and the confirmation names it.

## Impact

- New `src/icedepot/core/cost.py` and `src/icedepot/core/prices.json`; changes to `cli/main.py` and `README.md`.
- No new dependency. No AWS permission or setup stack change. The estimate makes no network call: rates come from the bundled file and the region from the local settings.
- Safety rules: nothing new reads or writes local files beyond the settings file already read today; rules 1 to 5 hold.
- `docs/SPEC.md` is unchanged: this piece follows 4.1, 5.1 step 4, 11 and 20 as written. The rates checked on 2026-12-17 match section 11; the data file adds the separate multipart request rates (starting a multipart upload and each part: $0.005 per 1,000) that section 11 calls "multipart part requests".
