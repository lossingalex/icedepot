# Proposal

## Why

Every M1 archive step is built (scan, hash, deduplicate, dry run with a cost estimate, thumbnails, upload, verify, safe-to-delete report and note, bucket README and write lock, catalog snapshots, keep-awake), but only from the terminal. The local page that `uvx icedepot` opens still says "Pre-alpha: archiving is not built yet." `docs/SPEC.md` 5.1 describes the archive flow as a page: pick a folder, see what will be archived and what it costs, confirm, watch the upload, then read which local copies are safe to delete. SPEC 6 also says every web action is available from the terminal and the other way round. This piece adds that page, reusing the same core functions as `icedepot archive`.

## What Changes

- New archive page at `/archive`, linked from the home page:
  - **Pick a folder:** type or paste a path, or use the app's own folder browser (`/archive/browse`, folders only, starting at the home folder). On macOS, a "Choose in Finder" button opens the system's folder dialog (`choose folder`, through `osascript`).
  - **Plan (dry run):** scan, hash and plan in the background, with progress. The page then shows files to upload and their size, files already archived, duplicates (of the archive and inside the folder), renamed keys, skipped, cloud-only and unreadable files, and the cost estimate (upload once, storage per month, least storage charge for 180 days). Nothing is uploaded at this step.
  - **Confirm:** one button names the number and size of files, the bucket and the estimated cost, and reminds that Deep Archive bills each file for at least 180 days. Without that press nothing is uploaded or written. "Start over" drops the plan.
  - **Upload with progress:** the same checks as the command line first (signed in through the IceDepot role, no bucket health problem, no other computer's lock), then the write lock, bucket README, upload and verify, with a progress bar of files and bytes. "Stop" ends the run after the current file, as Ctrl+C does in the terminal: what is verified is kept, and archiving the same folder again carries on.
  - **Result:** the summary (archived and verified, other paths recorded, already archived, thumbnails, failures left in place, manifest), the safe-to-delete report (whole folder, folders, loose files, files to keep with the reason), and a "Download the note" link that saves the "where did my files go" note wherever the browser saves files. The page says IceDepot did not delete anything.
- The page refreshes itself every 2 seconds while work runs (a `<meta http-equiv="refresh">`), so it needs no JavaScript and no new asset.
- Keep-awake (`core/awake.py`) and the bucket write lock with its renewal apply to page runs too: hashing and the upload each run inside keep-awake, in the worker thread.
- One run at a time per server: a second plan or upload while one runs is refused with a message.
- CSRF token on every form (SPEC 10.2): each POST must carry a hidden field derived from the launch token, on top of the cookie, Host and Origin checks.
- Home page: the status line becomes "Pre-alpha: not ready for real data yet." and the page links to the archive page.
- Core: a new `core/archive_job.py` runs the archive flow as a job with structured progress and results (no printing, no web imports): `prepare` (scan, hash, plan, estimate) and `upload` (checks, lock, README, carry out, report, snapshot, release). `archive.carry_out` takes an optional `stop` check, used by the page's Stop button. Two CLI helpers move into it so both share one copy: the local region for estimates and the catalog block written to `icedepot.json` after a snapshot.

## Not in this piece

- Windows' native folder dialog: the app's own folder browser works on every system; the native dialog can follow.
- Extra ignore patterns (`--ignore`) stay on the command line only; the form takes the folder and an optional collection name.
- A run that survives a server restart (the persistent job queue, SPEC 6): stopping the server stops the run as Ctrl+C would, and archiving the folder again carries on, as on the command line.
- HTMX (SPEC 6): not needed for one self-refreshing page; it can be vendored when the browse pages need partial updates.

## Capabilities

### New Capabilities
- `archive-page`: the archive flow in the local web page: folder picking, plan with cost estimate, confirmation, upload with progress and stop, result with the safe-to-delete report and the note download.

### Modified Capabilities
- `home-page`: new status line and a link to the archive page.
- `archive-upload`: carrying out a plan can be stopped by a check between files, not only by Ctrl+C.
- `local-web-server`: CSRF token on state-changing form posts.

## Impact

- New `src/icedepot/core/archive_job.py`, `src/icedepot/web/archive.py`, templates `archive.html`, `archive_job.html`, `browse.html`, CSS additions; small changes to `core/archive.py`, `web/app.py`, `web/security.py`, `cli/main.py` (two helpers now imported from core) and `home.html`.
- No new dependency. No new asset. No change to the setup stack or AWS permissions.
- Safety rules: local files are only read (the folder browser lists folder names only; the note is downloaded by the browser, not written by IceDepot); tests use moto, fakes and temporary folders only; no new network calls.
