# Proposal

## Why

`docs/SPEC.md` promises that the archive stays readable without IceDepot: a plain-language `README.txt` at the bucket root tells family, or a future owner, how to get files back with the AWS console (1, 4, story S6, 5 "Bucket README", 7). It also puts `icedepot.json` at the bucket root to mark the bucket: its layout version, the catalog generation of the newest snapshot and a short-lived write lock, so two computers never change the archive at the same time (7, 8.1). Both are in the M1 list (14). This change is that piece.

## What Changes

- **Bucket README.** Before an archive run writes anything, IceDepot makes sure `README.txt` is in the bucket, in `STANDARD`. It explains in plain words what the bucket is, what each folder holds, how to restore a file in the AWS console (Initiate restore, Bulk tier, wait up to 48 hours, then Download), the same with the AWS command line, that restores and downloads cost money, how to check a file with its SHA-256, and where the manifests are. It names the bucket and its region. A README that IceDepot wrote with an older text version is replaced by the new one (only if it is still the version IceDepot read). A README without IceDepot's mark (someone replaced it) is left alone. A README that cannot be written is reported and never stops the archive.
- **`icedepot.json`.** A small JSON file at the bucket root, in `STANDARD`, holding the layout version, the catalog generation (generation number, snapshot key, device name and time of the newest snapshot) and the write lock (device, start, expiry, lock ID). IceDepot creates it when it is missing.
- **Catalog generation.** Each new catalog snapshot gets the next generation number, kept in its object metadata (`icedepot-generation`) and in `icedepot.json`.
- **Write lock.** `icedepot archive` and `icedepot snapshot` take the lock before they write to the bucket and give it back when they finish. The lock lasts 15 minutes and is renewed every 5 minutes while the run goes on, so it clears by itself 15 minutes after a computer stops. Every change to `icedepot.json` is an S3 conditional write on the version IceDepot read, so two computers can never both take it. When another device holds the lock, the command stops before it writes anything and says which device holds it and until when. A lock left by a run that stopped can be removed with the new `icedepot unlock`, after a question.
- **Newer layouts.** A bucket whose `icedepot.json` has a layout version newer than this IceDepot knows is never written to: the command asks to update IceDepot.

## Not in this piece

- Catalog sync between computers on start (download a newer snapshot, upload a newer local one, merge): M2. The local catalog does not record its generation yet.
- Showing the lock on the home page or in `icedepot status`, and a web page for any of this.
- README translations. The README is in English.

## Capabilities

### New Capabilities
- `bucket-files`: `README.txt` and `icedepot.json` at the bucket root: their content, when they are written or replaced, the catalog generation and the write lock.

### Modified Capabilities
- `catalog-snapshots`: snapshots carry their generation number.
- `command-line`: `archive` and `snapshot` take the write lock and make sure the README is there; new `icedepot unlock`.
- `quality-checks` (new requirement): the "no overwrites" test allows replacing `README.txt` and `icedepot.json` with a conditional write on the version read (`IfMatch`), in one named file only.

## Impact

- New `src/icedepot/core/bucket_files.py` (the only code that may replace an object, and only those two keys), `core/readme.py` (the README text) and `core/marker.py` (`icedepot.json`, generation and lock). Changes to `core/snapshot.py`, `cli/main.py`, `tests/unit/test_no_overwrites.py`, `README.md` and `docs/SPEC.md` (8.1: lock duration and `icedepot unlock`). Tests with moto and temporary folders.
- `core/archive.py` and `core/media.py` are not touched.
- No new dependency. No AWS permission or setup stack change: `IceDepotUser` may already put objects anywhere in the bucket, and the stack already keeps noncurrent versions of `README.txt` and `icedepot.json` for 30 days (rules `icedepot-noncurrent-readme` and `icedepot-noncurrent-marker`). The lock is released by writing the file again, never by deleting it, so no delete permission is needed.
- Safety rules: rule 2 holds (nothing local is touched). Rule 3 holds: only `README.txt` and `icedepot.json` are ever replaced, always on the exact version read, and the bucket's versioning keeps the old one; nothing under `data/` is written or deleted here. Rules 4 and 5 hold.
- Cost: two to four small requests per run (GET, PUT), and one PUT every 5 minutes of upload; fractions of a cent.
