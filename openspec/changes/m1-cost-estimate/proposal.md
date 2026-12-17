# Proposal

## Why

`icedepot archive` now uploads, verifies and reports, but the user confirms an upload knowing only the number and size of the files. `docs/SPEC.md` asks for an upload cost and size preview before starting, with request fees and the 180-day minimum (4.1, 5.1 step 4, 11), and section 20 asks for the rates to live in one data file with the date they were checked. The catalog piece carried this to "the cost piece", which is this change.

## What Changes

- New price data file bundled with the app: the S3 rates the estimate uses for six regions (us-east-1, us-west-2, eu-west-1, eu-central-1, ap-southeast-1, ap-southeast-2), where they came from and the date they were checked (2026-12-17, from the AWS Price List API).
- New core estimate for an archive plan, read-only, with no network call:
  - one-time upload requests: one PUT per file that fits in one part, and for larger files one start, one request per 64 MiB part (or larger parts for very large files, as the upload does) and one finish, plus the checks (HeadObject) the archive makes: one after each upload and one before a multipart upload;
  - storage added per month: the bytes in Deep Archive, plus AWS's 40 KB overhead per archived object (8 KB at the S3 Standard rate, 32 KB at the Deep Archive rate);
  - the least these files will cost in storage, because Deep Archive bills each file for at least 180 days.
- `icedepot archive FOLDER --dry-run` and `icedepot archive FOLDER` print the estimate after the plan when there are files to upload, at the rates of the bucket's region, found as the sign-in finds it (IceDepot's settings, then the AWS CLI's saved region, then us-east-1; the dry run reads local settings only). For a region the file does not cover, no amounts are shown: IceDepot says it has no prices there and that the bill is likely higher than in US East.
- The confirmation question names the estimated one-time cost and cost per month, or says no estimate is available, next to the 180-day reminder it already gives.

## Not in this piece

- Thumbnails and previews are not uploaded yet, so they are not in the estimate; the thumbnail piece adds their bytes. The catalog snapshot (a few MB in S3 Standard) is left out too.
- Prices for regions beyond the six in the file.
- The batch manifest each run writes (one small S3 Standard object, well under a hundredth of a cent).
- Restore estimates (M3), the cost dashboard (after 1.0), and fees outside an archive run (AWS Budget, CloudTrail and similar from the setup stack).
- A web page for the estimate, which comes with the archive web page.

## Capabilities

### New Capabilities
- `cost-estimate`: the price data file and the estimate of what an archive plan costs in requests and storage.

### Modified Capabilities
- `command-line`: the archive dry run and the archive command print the estimate, and the confirmation names it.

## Impact

- New `src/icedepot/core/cost.py` and `src/icedepot/core/prices.json`; changes to `cli/main.py` and `README.md`.
- No new dependency. No AWS permission or setup stack change. The estimate makes no network call: rates come from the bundled file and the region from local settings (or the signed-in connection in a real archive).
- Safety rules: nothing new reads or writes local files beyond the settings file already read today; rules 1 to 5 hold.
- `docs/SPEC.md` is unchanged: this piece follows 4.1, 5.1 step 4, 11 and 20 as written. The us-east-1 rates checked on 2026-12-17 match section 11; the data file adds the separate multipart request rates (starting a multipart upload and each part: $0.005 per 1,000) that section 11 calls "multipart part requests".
