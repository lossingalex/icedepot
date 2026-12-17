## Context

The catalog (version 4) holds every archived object with its bucket, collection and relative path, a `media` row with the capture date for photos and videos, and a `thumbs` row per stored variant (`s256`, `poster`, `p1600`, `clip480`). `/previews/<sha256>/<variant>` serves any of them from the local cache or the bucket.

## Decisions

- **Which bucket.** As for search, the pages show the bucket of the catalog's latest batch (`Catalog.last_bucket`). Only verified objects are shown.
- **Own paths only.** The folder view lists each object at its own collection and path. Alias paths (the same content found elsewhere) are not repeated as files there; search indexes them.
- **Folders in SQL.** Subfolders are the next path part after the folder's prefix, grouped in SQL with `substr` and `instr`, so a folder of many thousand files is listed without loading every path. The prefix is compared with `substr(rel_path, 1, n) = prefix`, so no character of a path is read as a pattern.
- **Capture date.** The `media` capture date, else the file's modified time in local time, the same rule as search. Every file has one, so the timeline has no "undated" group.
- **Pages of 200.** The grid shows 200 files per page with previous and next links.
- **Lightbox.** SPEC 6 plans a small vendored MIT lightbox. A dialog with an image or a video element, previous, next and close takes about a hundred lines, so IceDepot ships its own (Apache-2.0) instead of a third-party file: no new dependency, no licence notice, and it fits the page's content security policy (`script-src 'self'`, no inline script). The tile itself links to the preview, so the page works without JavaScript.
- **Wider layout.** Grid pages use a wider main column than the text pages.
- **Bucket mismatch.** A preview of another bucket already gets a message from the preview route; the grid shows only the catalog's latest bucket, so this does not arise in normal use.

## Risks

- A catalog of hundreds of thousands of files: the timeline groups every row by month each time. SQLite does this in well under a second for 100,000 rows; an index on the date can come later if needed.
