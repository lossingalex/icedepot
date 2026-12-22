# Proposal

## Why

When a run is stopped halfway, its lock stays in the bucket for up to 15 minutes. The pages did not show it, and removing it needed `icedepot unlock` in a terminal.

## What Changes

- While another run holds the archive lock, every page shows **Archive locked** and the name of its computer in the menu. It comes with the other answers of AWS, so no page waits for it.
- The sign opens a page that says which computer holds the lock, since when, its last sign of life, and when it clears by itself. It explains what goes wrong when that computer is still working, and removes the lock after a box is ticked.
- Only the lock that was shown is removed. When it was renewed meanwhile, IceDepot is still working there, so it stays; the same when another run took a new one. `icedepot unlock` now does the same.
- The lock of this app's own work is not shown as a problem, and cannot be removed.
- `icedepot status` prints the lock too.

## Capabilities

### Modified Capabilities

- `bucket-files`: removing a lock, on the page and on the command line.
- `web-design`: the lock sign in the frame.
- `command-line`: `unlock` and `status`.
- `archive-page`: a run refused because of the lock, or that could not give its lock back, leads to the unlock page.
- `archive-delete`: the same for a delete refused because of the lock.

## Impact

- New `web/lock.py` and `/unlock`; `core/marker.py`, `core/status.py`, `web/shell.py`. One more small read when the overview or health page is opened, and at most one a minute while pages are opened. No new dependency, no new permission.
