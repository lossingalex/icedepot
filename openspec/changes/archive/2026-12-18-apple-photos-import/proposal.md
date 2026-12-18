# Proposal

## Why

Most family photos on a Mac live in the Apple Photos library, often with the originals only in iCloud. SPEC 5.4 and the M5 roadmap plan an Apple Photos import: pick albums or dates, export the originals with their metadata (downloading from iCloud where needed), archive them with the normal flow, then put the archived items in a Photos album so the user can delete them in Photos. A Live Photo is one photo in Photos but two files on disk (a still and a short video); both must be archived and shown as one item, and the photo must only be called archived once both parts are verified.

## What Changes

- **`icedepot photos albums`** (macOS): lists the albums of the Photos library with their number of items.
- **`icedepot photos import`** (macOS): selects items by `--album` (repeatable), `--from` and `--to` (capture date) or `--older-than N` (years), skipping items already in the album "IceDepot: archived". `--dry-run` shows how many items match, their size, how many are Live Photos and how many are only in iCloud, and changes nothing. Without it:
  1. The oldest items are exported, up to `--chunk-gb` (default 5 GB, at least one item), into a new chunk folder of the staging folder (`photos-staging` in the app data folder, or `--staging DIR`), in `YYYY/YYYY-MM-DD/`. Each export holds the original, an XMP sidecar with the Photos metadata (title, keywords, people, place, favorites), the Live Photo video next to its still with the same name, and with `--edited` the edited version as `<name>_edited`. Originals only in iCloud are downloaded. Two items with the same name on the same day get ` (2)`. Before exporting, the free space of the staging disk must exceed the chunk size plus 1 GB.
  2. The chunk folder is archived with the normal archive flow, into the collection `apple-photos` (or `--collection`), so keys are `data/apple-photos/YYYY/YYYY-MM-DD/<name>`.
  3. The items whose every exported file is safe to delete by the report are added to the Photos album "IceDepot: archived". A Live Photo whose video was not exported, or whose still or video is not verified, is not added and is listed. The user deletes the items in Photos; the app never does.
  4. The command ends by saying that the chunk folder only holds copies, verified in the archive, that the user can delete to free space, and to run the command again for the next chunk.
- **Live Photos as one item in the archive.** A photo and a video in the same folder with the same name before the extension, the video 5 seconds or shorter, are one Live Photo. The folder view, timeline and gallery show the photo with a "Live" mark and leave the video out of the grid; the lightbox shows the still and plays the video from it. Adding either part to the restore basket adds both. This reads the catalog only, so it also covers Live Photos copied from an iPhone into a plain folder, and it needs no catalog change.
- **Optional extra `apple-photos`**: osxphotos (MIT), only on macOS. The import is the only code that uses it, imported only when the command runs; without it the commands say how to install it.
- Core: `core/photos_import.py` (selection, chunks, staging names, the album decision, with the Photos library behind a small interface) and `core/live_photos.py` (pairing). The osxphotos adapter is `integrations/apple_photos.py`.

### Safety rules

No rule changes. The Photos library is only read, except adding archived items to the album "IceDepot: archived", as SPEC 5.4 plans. The export writes new copies into a new chunk folder only and never replaces a file. Nothing is deleted, moved or trashed: the chunk folders stay until the user deletes them. Removing them automatically would need an exception to safety rule 2, which is left to the maintainer.

### Out of scope

A web page for the import (M4 UX review), bursts kept together, the Windows "iCloud for Windows" folder (backlog), and removing staged copies automatically. Not tried on a real Mac: osxphotos and the Photos library are faked in tests.

## Capabilities

### New Capabilities

- `apple-photos-import`: the `photos albums` and `photos import` commands.

### Modified Capabilities

- `archive-browsing`: Live Photos shown as one item.
- `restore-requests`: both parts of a Live Photo go into the basket together.
- `packaging`: the `apple-photos` extra.

## Impact

- New `src/icedepot/core/photos_import.py`, `src/icedepot/core/live_photos.py`, `src/icedepot/integrations/apple_photos.py`, `src/icedepot/cli/photos.py`; `core/browse.py`, `core/restore.py`, `web/templates/_grid.html`, `web/static/lightbox.js`.
- New dependency, optional and macOS only: `osxphotos` in the `apple-photos` extra (`uv.lock` updated). Why: SPEC 6 picks it because it keeps metadata that Photos' own export drops and can download originals from iCloud. Its dependencies are MIT, BSD, ISC, Apache or PSF licensed; none is GPL.
- Tests with a fake Photos library, moto and temporary folders. README, CHANGELOG.
