## Context

See proposal.md for why. `icedepot archive` and the archive page sync before planning (`cli/main._sync_before_archive`, `core/archive_job._sync_first`). `icedepot report` opens the catalog read-only and never signs in (a promise in `specs/command-line`). `icedepot delete` signs in before planning but does not sync. The delete page plans from the catalog alone. `sync.load_records()` keeps, per bucket, `synced_at`: when this computer's catalog last matched the bucket's (a download, or its own snapshot).

## Goals / Non-Goals

**Goals:**
- A file deleted from the archive elsewhere is not called safe here when this computer can reach the bucket.
- When it cannot, the person is told how old the catalog is.

**Non-Goals:**
- Syncing from the delete page (see Decisions).
- Changing what the report counts as safe.

## Decisions

1. **Report: sync by default, `--offline` to skip.** The report is the one place that tells people to delete local files, so it should use the freshest catalog it can. It uses the same sign-in check as other commands (`status.overview`); when signed in to the report's bucket (the last bucket archived to, or the signed-in one when none is known yet), it calls `sync.sync` and prints the usual sync lines. A failed sync never stops the report. Alternative: keep the report offline and only print the catalog's age. Rejected: the person reads "safe to delete" and acts on it.
2. **One "last matched" text.** `sync.staleness_line(bucket)` builds "This computer's catalog last matched the bucket <bucket> at <time> (or: has never been synced with it). A file deleted from the archive on another computer since then may still be listed as safe to delete." from `load_records()`. The report and the delete command and page use it.
3. **Delete command syncs; the page does not.** The command signs in anyway, so a sync is one more step before the plan. On the web server, syncs run through `ArchiveRunner.run_other` so they never overlap an upload; a sync started from the delete page would have to wait for it, and the page would need a progress state. The page shows the staleness line and a link to the home page instead. The delete itself is safe either way: it takes the lock and merges before saving its snapshot.

4. **Live Photos (L2).** The pages show a Live Photo as one item, so deleting it means both files; the video would otherwise appear on its own afterwards. `live_photos.videos_of` uses the same pairing as the pages and the restore basket. A video that also belongs to a photo that stays is kept. The plan names every file before the typed confirmation. Alternative: only say that the video stays. Rejected: nobody deletes half a Live Photo on purpose, and the video can still be deleted alone by its key.

## Risks / Trade-offs

- [`icedepot report` is slower and needs the network when signed in] → `--offline` restores the old behaviour; a sync that is up to date is a couple of small requests.
- [Scripts that relied on "no AWS call"] → documented in the CHANGELOG as a change; `--offline`.
