# IceDepot audit after M5 and M6 (merged code on main)

> An old report, kept for the record. What it found in the code was fixed afterwards: see the [CHANGELOG](../CHANGELOG.md).

**Pinned to main at `2e574ab`** (PR 60, Photos staging cleanup). This covers everything merged since the full audit at `825e4dd` (PR 46): its fixes (PRs 47 to 49), M5 (PRs 50 to 53) and M6 (PRs 55 to 60), about 5,400 changed source lines. main had not moved when this was written.
Review only: this file is the only change. Nothing was commented or merged on GitHub, nothing ran against a real AWS account, nothing was published.

**Result:** the checks are green and most of the new code is carefully guarded (staging cleanup, Windows paths, the background service, the web delete form). But the new archive delete can remove originals it was not asked to delete, and the Photos import is not ready for a real Mac. Two high findings: (1) archive delete also removes every key the catalog lists as the file's thumbnails, and a stolen everyday sign-in can plant a `data/` key there through a snapshot or a manifest, so the owner's next delete removes another original for good while every catalog still calls it archived (reproduced in moto); (2) the Photos import can put an item in the album "IceDepot: archived" when its RAW file or its hidden burst frames were never exported, so deleting the album's items in Photos loses them. The second is masked today by a medium: the album step calls a method osxphotos doesn't have, so it fails on every real Mac.

How checked: `uv run poe check` on 2e574ab (format, lint and mypy clean; 1,722 passed, 9 skipped; core coverage 96.0%). `openspec validate --all --strict`: 33 passed, and all 13 changes since the last audit are archived. GitHub Actions on 2e574ab: CI (Linux and Windows, Python 3.11 to 3.13), macOS, CodeQL, dependency audit, secret scan and license check all green. Every file changed since 825e4dd was read, plus the modules they call (catalog, sync, rebuild, snapshot, storage, report, previews, share), the templates and scripts they touch, and the setup template. The osxphotos calls were checked against the source of osxphotos 0.78.3, the version `uv.lock` pins (wheel hash checked, read only, not run). Three findings were reproduced with scratch moto scripts outside the repository, deleted afterwards. Nothing was tried on a real Mac, Windows PC or AWS account (safety rule 1).

Suggested fix order, one PR each: H1, M2, H2, then M1 (M1 alone would expose H2), M3, then the lows.

---

## High

### H1. Archive delete removes any key the catalog lists as a thumbnail, so a planted row deletes other originals for good

`core/archive_delete.py:195-198` takes the keys to delete with each file from `cat.thumbs_for(obj.id)` as they are, and `:326-327` removes every version of each one through IceDepotAdmin, which may delete anything in the bucket (`aws/icedepot-setup.yaml:699-711`). The `thumbs` table accepts any key under any variant name (`core/catalog.py:130-136`).

Those rows don't only come from this computer. A sync downloads them from the bucket's snapshot (`core/sync.py:335-348`, through `catalog.replace_bucket`), and a merge or rebuild adds them from manifest lines (`core/rebuild.py:251-258`). A stolen everyday sign-in can write both: a new snapshot plus `icedepot.json` (the full audit's L9), or a new manifest. New manifest keys are allowed, and manifests are read in key order (`core/rebuild.py:139`), so `_manifests/0-x.jsonl.gz` is read first and its line wins for an existing key.

Reproduced in moto: computer A archives a.jpg and b.jpg and syncs. A second computer with the same everyday sign-in syncs, adds one thumbs row to a.jpg with the key `data/photos/b.jpg`, and syncs again (it uploads its snapshot). A syncs (downloads it), then deletes a.jpg only. The plan just says "with its 3 thumbnail or previews". After the delete, b.jpg has no version left in the bucket, A's catalog still says b.jpg is verified, and `report` lists the local b.jpg as safe to delete. A second script showed that `rebuild-catalog --from-manifests`, the recovery `docs/aws-access.md:36` recommends, keeps a row planted through a manifest and reports no problem.

This breaks the promise in `docs/aws-access.md:36` ("Nothing archived is lost"). The MFA guard on IceDepotAdmin doesn't help, because the owner passes it for their own delete. The gallery and share links already refuse such keys (`core/previews.py:142-143`, `core/share.py:262-265`): delete is the one place that trusts them.

Fix: in `plan`, derive the keys from the content, not from the row: `storage.thumbnail_key(obj.sha256, variant)` for each recorded variant that is in `media.VARIANTS`, and report any recorded key that differs instead of deleting it. In `delete`, refuse a thumbnail key that is not under `_thumbs/<sha[0:2]>/<sha>/`, refuse a main key outside `data/`, and HEAD the main key first: its `icedepot-sha256` and size must match the catalog. Also drop such rows when they come in (`replace_bucket`, `rebuild._object`) and record a problem, and have the plan list unexpected keys rather than a count. Then correct `docs/aws-access.md:36`.
Test: plant a thumbs row with a `data/` key, once through a downloaded snapshot and once through a manifest; delete the other file; the planted key's object must still have its version, and the plan must name the refused key.

### H2. The Photos import can mark an item as archived when part of it was never exported

`integrations/apple_photos.py:106-112` exports with osxphotos' defaults except for `download_missing`, `edited`, `live_photo`, `overwrite` and `sidecar`. Two parts of an item are left behind:

- the RAW file of a RAW+JPEG pair: `raw_photo` defaults to False in osxphotos 0.78.3 (`exportoptions.py:55` and `:112`: "if True, will also export the associated RAW photo");
- burst frames the user didn't pick: `PhotosDB.photos()` (called at `apple_photos.py:67`) leaves out non-selected burst photos (`photosdb/photosdb.py:3591-3597`), so they are never selected or exported.

`album_decision` (`core/photos_import.py:320-336`) and `_missing_part` (`:299-311`) only look at the files that were exported and at the two halves of a Live Photo. So the item goes into "IceDepot: archived", and the CLI tells the user to delete the album's items in Photos (`cli/photos.py:226-230`). Photos treats a RAW+JPEG pair as one photo, with no command to delete one half ([Apple Community user tip](https://discussions.apple.com/docs/DOC-11311)), so deleting it there removes the RAW for good, from iCloud too. Apple's guide doesn't say what deleting a burst does to its hidden frames ([Photos guide, bursts](https://support.apple.com/guide/photos/pht8745d2677/mac)); treat them as lost too.

Nobody can hit this today only because the album step always fails (M1). Fix it before M1, or in the same PR.
Fix: add `has_raw` and `burst` to `PhotoItem`. Export with `raw_photo=True`, and have `_missing_part` require the RAW file when `has_raw`. Leave burst items out of the album with a reason (for example "a burst: its other frames are not exported"), or export `photo.burst_photos` too and require all of them. Update the "Album of archived items" requirement in `specs/apple-photos-import`.
Test: with fakes, a RAW+JPEG pair whose RAW is not written is left out of the album; a burst item is left out (or all its frames are required).

## Medium

### M1. The album step calls a method osxphotos doesn't have, so it fails on every real Mac

`integrations/apple_photos.py:127` calls `PhotosAlbum(album).add_list(photos)`. In osxphotos 0.78.3, `PhotosAlbum` has `add`, `update`, `append`, `extend` and `photos`, and no `add_list` (`photosalbum.py:96-165`). The test fake defines `add_list` (`tests/unit/test_apple_photos_adapter.py:84-95`) and CI never installs the `apple-photos` extra, so nothing catches it. On a Mac every import ends with "Could not add the items to the album ...: 'PhotosAlbum' object has no attribute 'add_list'. In System Settings > Privacy & Security > Automation, let your terminal app control Photos", which sends the user to the wrong setting. Items are only skipped once they are in the album, and selection is oldest first (`core/photos_import.py:143`), so every later run exports, archives (deduplicated) and cleans up the same first chunk again and never moves on.
Fix: call `update(photos)` (or `extend`). `update` silently skips shared and unsaved syndicated photos and only logs other failures, so read the album back (`PhotosAlbum.photos()`) and list the items that did not get in. Make the fake match the real class, for example a macOS CI step that installs the extra and checks with `hasattr` and `inspect.signature` every osxphotos name the adapter uses (`PhotosDB.photos`, `album_info`, `ExportOptions` fields, `PhotoExporter.export`, `ExportResults` fields, `PhotosAlbum.update`). Then try one small album on a real Mac.

### M2. A delete that stops after the original is gone leaves it recorded as verified

`core/archive_delete.py:323-333` removes each file's original first, then its thumbnails, and only then its catalog records. If a thumbnail delete fails (any S3 or network error; `core/auth.py:38` allows 2 attempts), or `remove_object` raises, or Ctrl+C lands in between, the run stops with the original already gone, every version, and the object still "verified" in the catalog.
Reproduced in moto with a network error on the first thumbnail: no version of a.jpg is left, the catalog says verified, `report` lists the local a.jpg as safe to delete, and the next archive run plans it as "already archived", so it is never uploaded again. The CLI prints "Deleted 0 files and 0 thumbnails or previews" and "Error: stopped at data/photos/a.jpg: S3 refused to delete it (EndpointConnectionError)" (`cli/delete.py:51-71`), which reads as if a.jpg is still archived. With nothing in `result.deleted`, no snapshot is saved either (`:387-388`), so only a later merge, rebuild or audit notices.
Fix: remove the catalog records as soon as the original's last version is gone (or mark the object missing just before deleting it), then remove the thumbnails and list any that fail as leftovers instead of stopping. Count the file as deleted, and make the message say which originals were removed.
Test: an admin client that fails on `_thumbs/` keys, and a `remove_object` that raises; afterwards the catalog must not call the file verified, and the message must say the original was deleted.

### M3. The report and the delete plan use a catalog that may be days old, and since M6 that can call deleted files safe

`icedepot report` (`cli/main.py:1317-1343`) reads the local catalog and never syncs. Before M6 a stale catalog could only miss newer files, which is the safe direction. Now a file deleted from the archive on another computer stays "verified" here until this computer syncs, so `report` lists its local copy as safe to delete. The delete plan has the same gap (`cli/delete.py:88`, `web/delete.py:107`): paths that another computer recorded for the same content since the last sync are not shown, and that computer keeps calling them safe.
Fix: when signed in, sync before the report and before planning a delete, as archive runs do (`core/archive_job.py:375-385`). When offline or the sync fails, say when the catalog was last synced and that files deleted from the archive since then may still be listed.
Test: two catalogs in moto; A deletes a file; B's report no longer lists it as safe.

## Low

- **L1. Edits are not archived without `--edited`, but the item still goes into the album.** `integrations/apple_photos.py:101-104` exports the edited version only with `--edited`, and the album message (`cli/photos.py:226-230`) doesn't say edits were left out, so deleting in Photos loses them. Fix: pass `export_aae=True` (osxphotos then writes the adjustments as a small .AAE file that Photos can apply again), and either turn `--edited` on by default or say in the album message that edits are kept only with `--edited`.
- **L2. Deleting a Live Photo from the gallery removes only the still.** `web/templates/_grid.html:15` links Delete to the photo's id. The video stays and then shows up as a lone video. Fix: plan both files, as restore does, or say on the delete page that the Live Photo's video stays.
- **L3. The audit page shows raw error texts.** `web/audit.py:72-73` puts the AuditError text in the page, and `core/audit.py:236` builds it from the botocore message, which can hold the role ARN and account ID; a CatalogError can hold the catalog's path. `specs/local-web-server` says a response never holds such text. Fix: a fixed text in the page, the details in the log.
- **L4. Column names from a downloaded snapshot go into SQL.** `core/catalog.py:735-743` reads the column names of the incoming database with `PRAGMA table_info`, and `_insert_sql` (`:273-276`) pastes them into the INSERT that runs on the local catalog (`:806-842`). The same names must also form a valid SELECT first, and I found no working injection, but a snapshot is data a stolen sign-in can write. Fix: use the local schema's column names (a fixed tuple per table), and refuse a snapshot whose tables have other columns (`from_image`, `:1274-1294`).
- **L5. The delete summary only counts thumbnails, and says "3 thumbnail or previews".** `core/archive_delete.py:431-432`. With H1's fix, list any key that is not the standard one, and fix the plural.
- **L6. Photos items that fail come first on every run.** `core/photos_import.py:143` sorts oldest first and `take_chunk` takes from the top, so items that never export (or are always left out) are exported again first on each run; with enough of them, a run makes no progress. Fix: take them last, or skip the items that failed in the last run unless asked.
- **L7. On Windows, console programs open a window while the server runs as the background service.** The scheduled task runs `pythonw.exe` (PR 58), and `core/media.py:97-104` (ffmpeg and ffprobe for video thumbnails) and `web/archive.py:99-107` (PowerShell for the folder dialog) start console programs without `creationflags=subprocess.CREATE_NO_WINDOW`, so each run opens a console window. Not checked on a real PC. This was one of the PR 18 nits; the background service makes it visible.
- **L8. Chunked mode holds the archive lock for hours and still ignores a lost lock.** `cli/main.py:1554-1640`: the lock is held while waiting for free space, which can take days, and nothing checks `held.lost`, so the M1 audit's L1 is now more likely. Fix: check `held.lost` before each chunk and each file and stop, and consider giving the lock back while waiting.

## Earlier findings: status on 2e574ab

Full audit (825e4dd):

- **H1 the everyday sign-in can enrol its own MFA device: fixed in the template** (PR 47). MFA device changes need an MFA sign-in under 15 minutes old (conditional Allow plus explicit Denies), and root assigns the first device (`docs/aws-access.md`, setup guide). Existing stacks need an update, and the `aws login` MFA-age behaviour was not checked on a real account.
- **M1 two computers' catalogs lose each other's batches: fixed** (PR 49). `save_under_lock` merges first when the marker moved, and a download replaces only that bucket's records; `tests/unit/core/test_sync.py::test_two_computers_archive_in_turn` covers the scenario.
- **L1 to L7: fixed** (PR 48): note text, download resume (file id check), bmff overflow, status check errors, basket file order, printable names, half-written preview cache.
- **L8 web nits: fixed**, except the new audit page (L3 above).
- **L9 a stolen sign-in can repoint the catalog and the thumbnails: documented** in `docs/aws-access.md:36`, bucket policy not extended to `_thumbs/`. With archive delete this is now H1, and that paragraph is no longer true.

M1 audit (8bd6fde):

- **M3 an old copy of the setup template outside the repository: still open.** A copy of Dec 16 has no MFA conditions at all, so a stack made from it has an admin role without MFA and none of PR 47's fixes. Not a repository change: replace that copy with `src/icedepot/aws/icedepot-setup.yaml` from main.
- **L1 a lost lock doesn't stop the upload: open**, see L8 above.
- **L2 about 3 copies of memory below 89 MP: open** (`core/media.py:320`, `:373`).
- **L3 the web note can land in the folder it describes: open.**
- **L4 the cookie isn't tied to the port: open** (`web/settings.py:8`). The background service now keeps the server, and its token, alive for days.
- **L5 the standalone report trusts size and modified time: by design.**
- **L6 rebuild doesn't compare manifest sizes with the listing: open** (`core/rebuild.py:229-258`).
- **L7 the health check looks only at lifecycle rule IDs: open** (`core/health.py:173-186`).
- **L8 the no-delete guard doesn't see `tempfile.TemporaryDirectory`: open.** Its ALLOWED list now also has `core/service.py` unlink (IceDepot's own LaunchAgent file) and `core/photos_import.py` unlink and rmdir (the staging exception CLAUDE.md names); both are as intended.
- **L9 2 attempts per call: open** (`core/auth.py:38`); it also makes M2 more likely.
- **L10 coverage measures only core: open.**
- **L11 and L13: fixed.**
- **L12 PR 18 nits: mostly open** (`set_media` still uses INSERT OR REPLACE and drops `place`; no CREATE_NO_WINDOW, see L7 above).

## Checked and fine

- **Safety rule 2.** The only new local deletes are the Photos staging cleanup (`core/photos_import.py:367-420`). It removes only files this run exported, inside its own new chunk folder (`new_chunk_folder` never reuses one), refuses absolute paths, `..`, links and anything inside a `.photoslibrary`, and removes only empty folders. The adapter has no way to delete a Photos item. The service removes only its own LaunchAgent file.
- **Safety rule 3.** Archive delete is the only path that removes `data/`. It needs the typed word (CLI) or the CSRF token plus the typed word (web) and the MFA-guarded admin role, writes its `_deletions/` record first with If-None-Match, and lists versions by exact key. H1 and M2 are the gaps.
- **Safety rules 4 and 5.** No secret is printed or stored; the saved server link holds only the local launch token, in a file only the user can read. No new network calls: osxphotos runs locally, and the iCloud downloads are Photos' own, as SPEC 5 plans.
- **Web.** The delete, pause, resume and speed routes check the CSRF token, and their texts are fixed (the audit page is the exception, L3). The background server listens on 127.0.0.1 only, with the Host check.
- **Background service.** The plist is built with plistlib and the task XML is escaped; launchctl, schtasks and PowerShell get fixed arguments; the service runs only `serve --background`. The uvx cache caveat is in the README.
- **Windows.** Long paths, files in use and Windows names at restore are handled; restore downloads stay inside the chosen folder (`core/download.py:87-112`, `:160-164`); the folder dialog script takes no input.
- **Chunked mode and pause.** Chunked mode never removes a file; Pause on Enter reads only from a terminal.
- **Sync.** A download takes only that bucket's records, a merge keeps a copy of the local catalog first, and a lost lock saves no snapshot.
- **Integrity audit.** Read only: it lists, reads manifests and, with `--check-objects`, sends HEAD requests.
- **Live Photos.** The export needs both halves before the album; browse and restore keep them together.
- **OpenSpec.** All 13 changes since the last audit are archived, and the specs match the code read, except where a finding above says otherwise.
