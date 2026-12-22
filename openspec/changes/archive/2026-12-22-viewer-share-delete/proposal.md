## Why

A photo opened in a plain box with one long line of text under it, sharing and deleting led away to other pages, and the one step that cannot be undone looked like any other. Fourth step of the agreed redesign (2026-12-22): look at the photo, with everything about it at hand.

## What Changes

- A full screen viewer replaces the lightbox: the picture on a dark ground, arrows, a strip with the other files of the page, and a panel with when, where and with what it was taken, its size, folder, other paths, and whether it is archived, restoring or ready.
- Every file has a page of its own, `/file?id=...`, with the same facts. Tiles link to it, so files with no preview open too, and all works without JavaScript.
- The panel's main button adds the file to the restore basket without leaving the viewer.
- Share and Delete open over the viewer. Sharing starts on what works now: the preview, unless the restored copy is ready. The link has a Copy button.
- Delete sits under "More". It shows the picture, a red box with what goes and what it costs, the word to type, and the only solid red button of the app.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `archive-browsing`: the viewer, the page of a file, the tiles' links, delete.
- `share-links`: the share page in the viewer, the first choice, Copy.

## Impact

- `core/browse.py` (`details`), new `web/file.py`, `web/share.py`, `web/delete.py`, `web/restore.py`, templates, `static/viewer.js` instead of `static/lightbox.js`, `static/copy.js`, style sheet, tests, README, CHANGELOG. htmx is loaded on the library and folder pages. No new dependency and no new AWS call. The checks before a share or a delete do not change.
