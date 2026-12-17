## Why

M2 promises a way to look through the archive without restoring anything. Thumbnails, photo previews and video clips are already stored in normal S3 storage and served by `/previews/` (m2-previews), and the catalog knows every archived file, but no page shows them yet. SPEC 4.3 lists a folder view, a gallery grid with a lightbox and a timeline by capture date as Must items.

## What Changes

- A folder view on the local web page: the collections of the archive, then their folders and files as in the original folders, with a grid of thumbnails.
- A timeline: archived files grouped by year and month of their capture date (the file date when there is none), and a page per month with the same grid.
- A lightbox over the grid: a photo opens in its 1600 px preview (or its thumbnail), a video plays its 10-second clip (or shows its poster), with previous, next and close, from the keyboard too. It is a small script of IceDepot's own, served from `static/`; without JavaScript each thumbnail links to the preview itself.
- `icedepot folders [COLLECTION [PATH]]` and `icedepot timeline [YYYY-MM]` print the same lists in a terminal.
- The home page links to the folder view and the timeline.

Search and filters (catalog-search) are a separate change; the gallery page with a search box and filters builds on this grid and lightbox in a follow-up.

## Capabilities

### New Capabilities

- `archive-browsing`: folder view, timeline and lightbox, from the local catalog and the preview route only.

### Modified Capabilities

- `command-line`: `folders` and `timeline` commands.
- `home-page`: links to the folder view and the timeline.

## Impact

- Code: new `core/browse.py`, `core/catalog.py` (one generic read method, no schema change), `cli/main.py`, new `web/browse.py`, templates `folders.html`, `timeline.html`, `_grid.html`, `base.html` (a wider layout for grid pages), `home.html`, new `static/lightbox.js`, `static/icedepot.css`.
- No new dependency. No AWS call except through the existing preview route. Nothing is written anywhere: these pages only read the catalog. The five safety rules are unchanged.
