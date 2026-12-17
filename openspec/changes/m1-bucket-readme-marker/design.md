# Design

## Context

See proposal.md for why. What exists: `storage` writes every object with `IfNoneMatch="*"`, and a test (`test_no_overwrites.py`) refuses any `put_object` without it. `snapshot.save` writes `_catalog/catalog-…sqlite.gz` after every archive run that wrote to the catalog, and from `icedepot snapshot`. The setup stack lets `IceDepotUser` put objects anywhere in the bucket, never delete under `data/`, and keeps noncurrent versions of `README.txt` and `icedepot.json` for 30 days. Every S3 call carries `ExpectedBucketOwner` (added by `auth`).

## Goals / Non-Goals

**Goals:**
- Anyone with the AWS console can get files back by reading one file in the bucket.
- A bucket says what it is and which layout it uses.
- Two computers never write to the archive at the same time; a stopped run never blocks the archive for long.

**Non-Goals:**
- Sync of the catalog between computers (M2).
- Protecting against someone who edits `icedepot.json` by hand.

## Decisions

**1. One module may replace objects.** `core/bucket_files.py` reads a root file with its ETag, creates it with `IfNoneMatch="*"`, or replaces it with `IfMatch=<ETag read>`. It refuses any key other than `README.txt` and `icedepot.json`. The "no overwrites" test accepts `put_object` with `IfMatch` only in that file; everywhere else `IfNoneMatch="*"` stays required. A write refused with 412 (another write came first) raises `Conflict`, and the caller reads again.

**2. README text.** `core/readme.py` builds the text from the bucket name and region (plain ASCII, lines under 100 characters, `text/plain; charset=utf-8`). Object metadata: `icedepot-readme` (text version, now `1`) and `icedepot-schema`. Sections: what this bucket is; what is where (`data/`, `_thumbs/`, `_manifests/`, `_catalog/`, `_restores/`, `icedepot.json`); get one file back in the AWS console (open S3, the bucket, `data/`, tick the file, Actions, Initiate restore, days, Bulk retrieval, then Download once "Restoration status" shows completed; Standard retrieval is up to 12 hours and costs more); many files with the AWS CLI (`restore-object` with the Bulk tier, then `aws s3 cp`); costs; check a file (`icedepot-sha256` and the manifests, with the command on macOS, Linux and Windows); what not to do (do not delete, rename or change the storage class under `data/`); where IceDepot's code and bucket layout are published.

**3. When the README is written.** `readme.ensure(s3, bucket, region)` returns `written`, `updated`, `up to date` or `kept` (no IceDepot mark):
- No `README.txt`: create it.
- `icedepot-readme` lower than the current version: replace it, on the ETag read.
- Same or higher version: leave it.
- No `icedepot-readme` mark: leave it (someone chose their own README).
A conflict is read again once. Any failure becomes a `ReadmeError` that the command prints as a warning; the archive goes on.

**4. `icedepot.json` content.**
```json
{
  "icedepot": "bucket marker",
  "layout_version": 1,
  "catalog": {"generation": 3, "snapshot": "_catalog/catalog-…sqlite.gz", "device": "studio-mac", "saved_at": "2026-12-17T14:05:09Z"},
  "lock": {"id": "9f2c41d0", "device": "studio-mac", "since": "…Z", "expires": "…Z"},
  "updated_by": "IceDepot 0.1.0a1"
}
```
`catalog` and `lock` are `null` when there is none. Times are UTC, ISO 8601 with `Z`. Stored in `STANDARD` as `application/json` with `icedepot-schema` metadata. Reading checks the `icedepot` value, a whole-number layout version, and the shape of both blocks; anything else is "cannot be read". A layout version above IceDepot's (`1`) means "made by a newer IceDepot": nothing is written.

**5. Device name.** The computer's network name (`platform.node()`), cut to 63 characters of letters, digits, spaces, dots, dashes and underscores, else `unknown computer`. It is only shown to the user and written into their own private bucket.

**6. Lock.** `marker.acquire(s3, bucket)`:
1. Read `icedepot.json` (none: start from an empty marker).
2. Lock present, not expired and not this run's: raise `LockBusy` with the device and expiry.
3. Else write the marker with a new lock (random 8-hex ID, now, now + 15 minutes), `IfNoneMatch="*"` when the file was missing, `IfMatch` otherwise. Conflict: back to 1, up to 3 times, then `LockBusy`.
4. An expired lock is taken over, and the command says so.

`Held.keep_alive()` starts a background thread that renews the lock every 5 minutes (same steps, only while the lock is still this run's ID). `Held.release(catalog_info=None)` writes the marker with `lock: null` and, when a snapshot was saved, the new catalog block, in one write. If the lock was taken over meanwhile (only possible after 15 minutes without renewal), release writes nothing and says so. The commands release in a `finally`, so an error or Ctrl-C still frees the lock; a run that is killed leaves the lock to expire. Expiry is judged with the reader's clock; a computer whose clock is many minutes off can misjudge it, which the 15-minute window absorbs for ordinary drift.

**7. Generation.** `snapshot.save(..., generation_after=N)` gives a new snapshot generation `max(N, generation in the newest snapshot's metadata) + 1`, kept in `icedepot-generation`. `N` is the generation in `icedepot.json` (0 when none), so the number keeps rising even if `icedepot.json` was lost. An unchanged catalog gets no new generation; when `icedepot.json` does not name the newest snapshot yet, the release fills the catalog block from it.

**8. Commands.**
- `archive`: after the sign-in check and before hashing, a read-only look at `icedepot.json`: busy lock, unreadable file or newer layout stop the command ("Nothing was read or uploaded"). After the confirmation (or before the snapshot when there is nothing to upload): take the lock (busy: "Nothing was uploaded"), make sure of the README, upload, report, snapshot, release with the catalog block. A dry run reads and writes nothing in the bucket.
- `snapshot`: take the lock, save, release with the catalog block. Busy: exit 1.
- `unlock`: shows the lock and asks "Remove the lock held by <device> since <time>? Only do this if IceDepot is not running there." (`--yes` skips the question), then writes the marker with `lock: null`. No lock: says so, exit 0. An unreadable `icedepot.json`: asks to replace it with a new one (catalog block empty; the next snapshot fills it). A newer layout: refuses, exit 1.

## Risks / Trade-offs

- [A run killed while it holds the lock] → the lock expires 15 minutes after the last renewal; `icedepot unlock` clears it sooner.
- [A lock renewal fails for a while (network)] → after 15 minutes another computer may take the lock; the run goes on (uploads never overwrite), and its release then writes nothing and warns. Two catalogs may then differ, which M2's sync handles by rebuilding from manifests.
- [README text goes stale with AWS console changes] → the text version allows replacing it in a later release.
