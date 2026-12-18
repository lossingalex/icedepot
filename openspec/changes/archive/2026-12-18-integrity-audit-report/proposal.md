## Why

The archive keeps the same facts in three places: the objects under `data/` in the bucket, the local catalog and the batch manifests under `_manifests/`. They can drift apart (a run that stopped, a lost or old catalog, a manifest that cannot be read, an object changed outside IceDepot), and today nothing tells the user. SPEC section 4 plans an integrity audit report for 1.0 (M6).

## What Changes

- **Read-only audit** of the signed-in bucket: list `data/`, `_manifests/` and `_thumbs/`, read every manifest, read the local catalog's records of that bucket, and compare them. Nothing is written to the bucket or to the local catalog, and no local file is read.
- **Findings** are grouped by kind. Problems:
  - recorded as archived in the catalog, but not in the bucket;
  - in the bucket, but not in the catalog;
  - in the bucket and the catalog, but in no manifest, for a finished batch;
  - listed in a manifest and in the bucket, but not in the catalog;
  - mismatches: size, SHA-256, CRC64NVME checksum, collection or path, modified time or storage class differ between the bucket, the catalog and the manifest;
  - a key listed as an object in more than one manifest;
  - a manifest that cannot be read, or a line with a missing or wrong field;
  - an alias (other path of a duplicate) in a manifest but not in the catalog, or the other way round;
  - a thumbnail or preview the catalog records but the bucket does not hold.
- **Notes** (not problems): uploads of an unfinished run (the next archive run finishes them), objects a catalog rebuild recovered from their metadata (no manifest lists them), objects the catalog already marks missing, objects listed only in a manifest (expected after a delete from the archive), and thumbnails no catalog record uses.
- **Optional object check** (`--check-objects` on the command line, a box on the page): one HeadObject per object under `data/`, to compare the stored `icedepot-sha256`, CRC64NVME checksum and size with the catalog and the manifest. It reads object metadata only, never object content, so nothing is restored. Off by default because it makes one request per file.
- **`icedepot audit`** prints the counts and the findings, suggests `icedepot sync` or `icedepot rebuild-catalog` when the catalog lags behind the bucket, exits 1 when there is a problem, and `--json` prints the report as JSON.
- **Web page `/audit`**, linked from the home page: a button runs the audit in the background (as the server's one run, so it never overlaps an archive run or a sync) and the page shows the last result.

## Capabilities

### New Capabilities

- `integrity-audit`: what is compared, the kinds of findings, the optional object check, `icedepot audit` and the audit page.

### Modified Capabilities

None.

## Impact

- Code: new `core/audit.py`, `web/audit.py`, `web/templates/audit.html`; `cli/main.py`, `web/app.py`, `web/templates/home.html`.
- No new dependency, no IAM change: the everyday role already lists the bucket, reads `_manifests/` and reads object metadata under `data/`.
- Safety rules: only reads. No local file is read, moved or deleted; nothing under `data/` or `_manifests/` is written; no secret is printed or stored. Tests use moto and temporary folders.
