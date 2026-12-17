## Why

M3 (docs/SPEC.md section 14) brings files back from the archive. Sections 4.4, 5.3 and 11 ask for a restore basket, a cost and time estimate (Bulk by default), restore requests to S3, and status tracking until the temporary copy expires. Today nothing in IceDepot can ask S3 for a restore: people must use the AWS console file by file. This change adds the first half of M3: the basket, the estimate, the requests and their status, in the core, the command line and the web page. Downloading with SHA-256 checks, free-download mode, the summary email check and share links come in later changes.

## What Changes

- **Restore basket.** Archived files of the current bucket can be added to one open basket per bucket: by key, by folder (all files under it), by month, or by a search with its filters. Only verified files of that bucket can be added; a file is in the basket at most once; a basket holds at most 1,000 files. Files can be removed and the basket emptied.
- **Restore estimate.** For the basket's files, the tier (Bulk or Standard) and the number of days the temporary copy is kept (1 to 30, default 7): the retrieval fee per GB, the restore requests, the temporary copy at the S3 Standard rate for those days, the download requests, and the download fee beyond the free 100 GB per month, with the time by which the files should be ready (Bulk 48 hours, Standard 12 hours). Bulk is the default. The rates of these items are added to the bundled price file for every region it covers (AWS Price List, checked 2026-12-17).
- **Restore requests.** Requesting a basket writes the basket file `_restores/<basket-id>.json` (the list of keys, which the setup stack's restore email function already reads) and then asks S3 to restore each file with the chosen tier and days. Each file's answer is recorded: requested, already restored (the copy is kept longer), already in progress, or refused with the reason. A request that stopped part way can be run again: it sends only the files not requested yet. Requests run a few at a time, so a basket of 1,000 files does not take minutes.
- **Restore status.** For each requested basket, IceDepot asks S3 (HeadObject) where each file stands: in progress, ready with the date its copy expires, or no longer restored (expired). It shows the counts, the ready-by time and the expiry. The basket file stays in the bucket, so the email function can send one summary when the whole basket is ready.
- **Command line.** `icedepot restore add|remove|clear|show|request|status|list`.
- **Web page.** A Restore page with the basket, its estimate for both tiers, the request form, and the list of requests with their status. The gallery, folder and timeline pages get a tick box on each file and buttons to add the files ticked, all files found by a search, all files of a folder, or all files of a month.

Plan change (docs/SPEC.md is updated in this pull request): restore baskets and requests are kept in their own local file, `restores.sqlite` in the app data folder, not in the catalog (SPEC 8 listed `restores` and `restore_items` tables in the catalog). The catalog is copied between computers by catalog sync (8.1) and its snapshots are compared by content; keeping restores apart means filling a basket never makes the catalog look changed, and a catalog downloaded from another computer never drops a basket. The basket files under `_restores/` remain the shared record in the bucket. The 1,000-file basket limit is new: it keeps the restore email function within its time limit (SPEC 17, question 12); larger restores go as several baskets until free-download mode splits them.

## Capabilities

### New Capabilities

- `restore-requests`: the restore basket, restore requests, restore status, the `icedepot restore` commands and the Restore page.

### Modified Capabilities

- `cost-estimate`: restore rates in the price file and the restore estimate.
- `archive-browsing`: tick boxes and add-to-basket buttons on the gallery, folder and timeline pages.

## Impact

- Code: new `core/restore.py`, `cli/restore.py`, `web/restore.py` and `restore.html`, `restore_basket.html`; `core/cost.py` and `prices.json`; the grid, gallery, folder and timeline templates; `web/app.py`, `cli/main.py`.
- No new dependency. No change to the setup stack: `IceDepotUser` already may call `s3:RestoreObject`, read objects and write under `_restores/`, and the restore email function already reads `_restores/<id>.json`. Existing stacks need no update.
- AWS calls added: `PutObject` of the basket file (with `If-None-Match`, never replacing one), `RestoreObject` and `HeadObject` on `data/` keys. Restore requests cost money: the command line and the web page always show the estimate and ask for confirmation first. Tests use moto only.
- Safety rules: nothing under `data/` is written, replaced or deleted (a restore makes a temporary copy and leaves the archived object as it is); no local file is read, written or deleted besides `restores.sqlite`.
