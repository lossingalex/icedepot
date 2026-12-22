## Why

The archive could be looked through on two pages, a flat gallery and a list of months, and neither showed where a year or a month starts among thousands of files. Second step of the agreed redesign (2026-12-22): one Library.

## What Changes

- `/library` replaces `/gallery` and `/timeline`: files under the month they were taken, links to each year, the same search and filters. The old addresses lead to the new page.
- Filters for the type, and for files being restored or ready, are one tap with their number of files. The other filters are folded away.
- A bar shows the number and size of the files ticked and adds them to the restore basket. A whole month can be ticked at once, and a range with Shift.
- Files being restored or ready to download carry that word on their picture.
- Collections and folders are cards with a picture from inside them.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `archive-browsing`: the library, the folder cards, state words, choosing files.
- `catalog-search`: how the files found spread over types and months.
- `home-page`: links to the library.

## Impact

- `core/search.py`, `core/browse.py`, `core/restore.py` (`file_states`), new `web/library.py` instead of `web/gallery.py`, `web/browse.py`, templates, `static/selection.js`, tests, README, `docs/SPEC.md`, CHANGELOG. No new dependency and no AWS call. The commands `icedepot timeline` and `icedepot folders` stay as they are.
