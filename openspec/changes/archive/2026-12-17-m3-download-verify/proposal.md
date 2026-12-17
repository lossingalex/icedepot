## Why

M3 (docs/SPEC.md section 14) ends with the files back on the computer. Sections 4.4 and 5.3 step 5 ask for a download to a chosen folder with SHA-256 verification, and a free-download mode that splits large restores across months so they stay within the free 100 GB of internet transfer per month. Today IceDepot can request a restore and follow its status (change `m3-restore-requests`), but the restored copies must still be fetched by hand in the AWS console, with nothing to check them against the archive.

## What Changes

- **Download and verify.** For a requested basket, IceDepot downloads each file whose restored copy is ready into a folder the user chooses, as `<folder>/<collection>/<path>`, computes its SHA-256 while it arrives and compares it with the catalog's. Each file is recorded in `restores.sqlite`: downloading, verified, damaged (checksum differs) or failed, with its local path.
- **Never overwrite a local file.** A new file is created only where no file exists (exclusive create). When a file with the same name is there already and has the same SHA-256, it counts as verified and nothing is downloaded; otherwise the download goes to a free name such as `photo (restored).jpg`. A download that stopped part way (the app closed, the network dropped) is resumed from where it stopped on the next run, in the same file. A damaged file is never removed or renamed (safety rule 2): it is reported, and a new download goes to a new name. Paths from the catalog that would leave the chosen folder are refused.
- **Free disk space.** Before downloading, IceDepot checks that the folder's disk has room for the files left to download.
- **Free-download mode.** IceDepot keeps a count of the bytes it downloaded from S3 on this computer in each calendar month (UTC). The free allowance left is 100 GB minus that count (IceDepot cannot see other downloads from the AWS account, and says so). With free-download mode, a download stops at the allowance left and the rest waits for next month; a restore request takes only the basket's files that fit in the allowance left (counting files already requested this month and not downloaded yet), and the other files go back into a new open basket for next month. Restore estimates now use the allowance left instead of the whole 100 GB.
- **Command line.** `icedepot restore download [ID] [--to FOLDER] [--free-only]`, `icedepot restore request --free-only`, and the allowance left in `icedepot restore show`.
- **Web page.** The page of a requested basket gets a download form (folder, free-download mode), shows the download's progress while it runs (in the background, so the page stays usable), and each file's download state and local path. The request form on the Restore page gets the free-download mode box.

## Capabilities

### New Capabilities

- `restore-downloads`: downloading restored files with SHA-256 verification, the never-overwrite rule, resume, the free allowance count and free-download mode for downloads and requests, the `download` command and the download form.

### Modified Capabilities

None. The new requirements live in `restore-downloads`; the `restore-requests` commands and pages keep their requirements and gain the options described there.

## Impact

- Code: new `core/download.py`; `core/restore.py` (a second migration of `restores.sqlite` with the tables `downloads` and `fetched`, free-download mode in `request`); `core/cost.py` (the free allowance in bytes); `cli/restore.py`; `web/restore.py`, `restore_basket.html`, `restore.html`, `icedepot.css`.
- No new dependency. No change to the setup stack: `IceDepotUser` may already read objects under `data/`. Existing stacks need no update.
- AWS calls added: `GetObject` (with a `Range` when resuming) on `data/` keys of restored files. Downloads beyond the free allowance cost money; the estimate already includes them, and free-download mode avoids them. Tests use moto only.
- Safety rules: nothing under `data/` is written, replaced or deleted. Local files are created only where none exists, and only appended to when resuming a download that IceDepot recorded as its own and unfinished; no local file is deleted, moved, renamed or replaced, so the "No code path deletes local files" test keeps its single exception.
