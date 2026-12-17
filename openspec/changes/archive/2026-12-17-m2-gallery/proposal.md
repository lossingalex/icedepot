## Why

SPEC 4.3 asks for a gallery grid with a lightbox, full-text search and filters on the local web page. Search and filters exist in the catalog and the command line (catalog-search, `/api/search`), and the grid and lightbox exist for the folder view and the timeline (m2-browse-views), but no page lets the user type words and narrow the archive down.

## What Changes

- A gallery page, `/gallery`: a search box and filters (type, capture dates, smallest and largest size, camera, collection) and an order, over the same thumbnail grid and lightbox as the folder view. With nothing typed it shows the whole archive, newest first.
- The form is a plain GET form: every search has its own address and works without JavaScript.
- The browse pages' menu and the home page link to the gallery.

## Capabilities

### Modified Capabilities

- `archive-browsing`: the gallery page.
- `home-page`: a link to the gallery.

## Impact

- Code: new `web/gallery.py` and `gallery.html`; `core/browse.py` makes its item lookup public and takes the capture-date rule from `core/search.py` instead of repeating it; `web/app.py`, the browse menu, `home.html`, `icedepot.css`.
- No new dependency, no AWS call, nothing written. The five safety rules are unchanged.
