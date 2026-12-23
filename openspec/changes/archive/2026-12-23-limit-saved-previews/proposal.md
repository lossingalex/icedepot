# Proposal

## Why

IceDepot keeps a copy of every thumbnail, photo preview and clip on the computer after the first view, so it is not downloaded again. Nothing limits these copies and nothing ever removes them: on a large archive they slowly fill the disk. The maintainer asked (2026-12-23) for a maximum size that can be changed in a settings page.

## What Changes

- The saved pictures take at most 5 GB by default. When they take more, IceDepot removes the ones looked at longest ago, until they take 90% of the limit.
- A new **Settings** page, reached from the menu, shows how much room they take and lets the user choose the limit, from 1 to 1,000 GB.
- `icedepot settings` shows the same, and `--preview-limit GB` changes it.

## Safety rule 2: a narrow exception

Rule 2 says that no code path deletes a local file. A limit cannot be kept without removing something, so this change adds one exception, and only this one: **IceDepot removes copies of previews that it downloaded itself, in the `previews` folder of its app data folder.**

- Each of them can be downloaded again: the original stays in Deep Archive and the preview stays in the bucket. The bucket is not touched.
- A file is removed only when it is a regular file, exactly three levels down (`previews/<2 hex>/<64 hex>/<name>`), with one of the names IceDepot gives. Links are never followed or removed, and any other file or folder is left alone and not counted.
- The code is one small module, `core/preview_cache.py`, named in the safety test that fails on any other delete. The rule's text in `CLAUDE.md` and `docs/SPEC.md` names the exception.

## Decisions

- **Last use is the modified time of the copy.** IceDepot sets it when it shows the picture. The access time is not reliable: many systems do not keep it, and a backup program changes it.
- **Down to 90%, not just below the limit,** so that a full folder is not listed again for every new picture.
- **Pictures shown in the last 5 minutes stay,** so a picture is never removed while a page loads it. The folder can go over the limit for that time.
- **The room taken is counted now and then, not at every picture.** Listing the folder can take seconds when it holds hundreds of thousands of files, so it runs in the background, on the first download of a run and after each tenth of the limit. In between, IceDepot adds up what it downloads.
- **No "delete all" button.** Lowering the limit gives room back, and the folder can be removed by hand.
- **Whole GB, from 1 to 1,000.** Below 1 GB the previews of one long look would not fit.
- The preview route gives its own `ETag`, made from the content's SHA-256: a video that is playing must not look changed because its copy was marked as used.

## Not in this change

- Files left by a download that was killed (`.download-…`) are not removed, as before.

## Impact

- New: `core/preview_cache.py`, `web/settings_page.py`, `settings.html`, one icon (Lucide `settings`). Changed: `core/previews.py`, `core/config.py`, `web/previews.py`, `web/shell.py`, `web/app.py`, `cli/main.py`, `base.html`, `icedepot.css`. No new dependency, no change to the setup template, no AWS call.
