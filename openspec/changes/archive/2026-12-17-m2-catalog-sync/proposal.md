## Why

The archive is often used from more than one computer, each with its own local catalog (SPEC 8.1). Today a second computer sees nothing the first one archived until someone runs `icedepot rebuild-catalog` by hand, and a computer whose run ended before its snapshot never sends its catalog. M2's exit criterion asks that a second computer shows what the first one archived.

## What Changes

- **Sync record per bucket.** Each computer remembers, per bucket, the catalog generation and snapshot it last matched and the SHA-256 of its local catalog at that moment, in `catalog-sync.json` in the app data folder (no secrets). A missing or unreadable record means "never synced".
- **`icedepot sync`** compares the local catalog with the bucket's newest snapshot (from `icedepot.json`, or the newest snapshot under `_catalog/` when the marker names none) and does one of:
  - **Up to date:** nothing changed on either side.
  - **Bucket newer:** the local catalog is unchanged since the last sync (or empty), the bucket has a newer snapshot: download it into the local catalog.
  - **Local newer:** the bucket has not changed, the local catalog has (for example a run that ended before its snapshot): take the archive lock, save a snapshot, write its generation to `icedepot.json`.
  - **Both changed:** never pick one silently. Under the lock, rebuild from the local catalog plus every manifest of the bucket whose batch it does not hold, recover objects from their metadata, mark missing objects, keep a copy of the old local catalog, save the result as a new snapshot, and say so. Tags, notes and favorites do not exist yet; their merge by most recent change comes with them (backlog).
  - **Lock held by another computer:** a download still happens (reading only); an upload or a merge is left for later and the command says which computer holds the lock.
- **After every snapshot this computer saves** (archive, `icedepot snapshot`, sync), the sync record is updated once `icedepot.json` names that snapshot, so the computer does not take its own snapshot for a change from another computer.
- **`icedepot archive`** syncs first, after the sign-in check and before planning, so files the other computer archived count as already archived. A failed sync is a warning; the archive goes on (S3 still refuses overwrites).
- **Home page:** when signed in, the page syncs once per server run in the background and shows one line on the catalog (up to date, downloaded from which computer, uploaded, merged, or why not), with a "Sync now" button.

## Capabilities

### New Capabilities

- `catalog-sync`: the sync record, the four cases, the lock rules, `icedepot sync`, sync before archive, and the home page line.

### Modified Capabilities

None. Snapshots, the marker and the rebuild keep their behaviour; the rebuild gains an internal option to start from a given catalog.

## Impact

- Code: new `core/sync.py`; `core/snapshot.py` (the SHA-256 of a saved snapshot, the newest snapshot), `core/rebuild.py` (start from a given catalog), `core/archive_job.py`, `cli/main.py`, `web/app.py`, `web/templates/home.html`.
- No new dependency, no IAM change: only actions the everyday role already has (`_catalog/` read and write, `icedepot.json` conditional writes, list and read `_manifests/` and `data/` metadata).
- Safety rules: local files are only read; the only local file written besides the catalog and its copy is `catalog-sync.json` in the app data folder. Nothing under `data/` is written or deleted. No secret is stored. Tests use moto and temporary folders.
