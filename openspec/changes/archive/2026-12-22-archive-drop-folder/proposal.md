# Proposal

## Why

To archive a folder, a person must find it again in a dialog, though it is often already open in the Finder. Dragging it onto the page is what they try first.

## What Changes

- On macOS, a folder (or files of one folder) dropped anywhere on the Choose step of the archive page is put in the form, with its full path, as when it is chosen in the Finder.
- When IceDepot cannot tell for certain which folder was dropped, it chooses nothing, says so, and leaves the other ways to choose.
- Elsewhere nothing changes: Windows and Linux do not keep the path of the last drag.

## Capabilities

### Modified Capabilities

- `archive-page`: a folder or files dropped on the page.

## Impact

- New `core/dropped.py`, `web/archive.py`, the archive template, a small vendored script, the style sheet, README, CHANGELOG.
- No new dependency. No command: a folder can already be dragged into a terminal window.
- Safety rules: local files are only read, and here only names, and the first bytes of a dropped file.
