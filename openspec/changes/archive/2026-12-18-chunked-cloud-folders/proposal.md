# Proposal

## Why

Most files people want to archive sit in folders synced by iCloud Drive or Google Drive for desktop, and many of them are cloud-only: reading them downloads them. Today IceDepot checks that all the cloud-only files fit on the disk before it reads anything, and refuses when they do not. A 300 GB iCloud Drive folder on a laptop with 60 GB free cannot be archived at all. SPEC 4.5 and 5.5 plan a chunked mode for v0.5 (M5): download, archive and verify a few GB at a time, and pause between chunks while the user frees space. The app never removes local files itself.

## What Changes

- **Chunks.** The scanned files are split, in scan order, into chunks that each download at most a set size (5 GB by default, 1 to 1,000 GB). Files already on the disk download nothing and join the chunk being filled. A cloud-only file larger than the size gets a chunk of its own.
- **One chunk at a time.** For each chunk: wait until its cloud-only files fit on the disk with 1 GB to spare, hash its files, plan them against the catalog, upload and verify, and write its manifest. Each chunk is its own batch. Files archived by an earlier chunk count as archived for the later ones, so a later duplicate becomes an alias.
- **Waiting for space.** When the next chunk does not fit, the run says how much space it needs, lists the files and folders safe to delete so far, and explains how to free space: delete files listed as safe, or make files online-only again (Finder: Remove Download). It checks the free space again every 15 seconds and carries on by itself. IceDepot never deletes, moves or evicts a file.
- **Carrying on.** Files the catalog already records as archived at the same path, with the same size and modified time, are not read again. A stopped chunked run started again downloads only what is left.
- **Command line.** `icedepot archive FOLDER --chunked` turns the mode on, `--chunk-size GB` sets the size (and turns it on). The command prints the chunks, a cost estimate that counts every unread file as uploaded (the real cost can only be lower, as duplicates are found later), and asks once. After each chunk it prints the chunk's summary and the count safe to delete so far, and saves a catalog snapshot. At the end it prints the totals and the usual safe-to-delete report and note. `--dry-run --chunked` lists the chunks and the estimate without reading any file. Ctrl+C stops after the current step; Enter still pauses the uploads, and `--speed-limit` still applies.
- **Hints.** When a folder's cloud-only files do not fit, `icedepot archive` and the archive page say that chunked mode archives it a few GB at a time.

### Out of scope

Chunked mode on the archive page (and so in the background service, which serves the page): the page keeps its one-pass flow and points to the command for now. That is a follow-up. IceDepot does not make files online-only itself: on macOS that would need `brctl evict` or File Provider calls on the user's files, which safety rule 2 keeps outside the app. Apple Photos import (its own change) exports in chunks the same way but is separate.

## Capabilities

### New Capabilities

- `chunked-archive`: splitting a folder into chunks, waiting for space, archiving chunk by chunk, carrying on without reading archived files again.

### Modified Capabilities

- `command-line`: `--chunked`, `--chunk-size`, the chunked output and the hint when space is short.
- `archive-page`: the hint when space is short.

## Impact

- New `src/icedepot/core/chunks.py`; `cli/main.py` (options, chunked run, hint, safe list helper); `core/archive_job.py` (hint text).
- Tests: `tests/unit/core/test_chunks.py` (moto) and `tests/unit/test_cli_archive_chunked.py`.
- README, CHANGELOG. `docs/SPEC.md` unchanged: the plan already lists chunked mode for v0.5.
- No new dependency. Safety rules unchanged: local files are only read; nothing new is written to the bucket beyond the usual objects, thumbnails, manifests and snapshots.
- Not tried on a real iCloud Drive or Google Drive folder: cloud-only files are faked in tests, and the upload runs against moto.
