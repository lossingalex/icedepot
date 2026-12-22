## Why

A restore was hard to follow: the price of each speed was a line of small print, a box had to be ticked to accept it, and a request was called "20261219T203508Z-e842e6" with a word such as "waiting" beside it. Fifth step of the agreed redesign (2026-12-22): choose a speed, then follow a named request.

## What Changes

- The two speeds are two cards with the time the files should be ready, the price, and a button that names that price. The box "I understand that this restore costs money" is gone (agreed 2026-12-22).
- A button only requests the files its price was for: when the basket changed in between, nothing is requested and the page shows the new price.
- The days have minus and plus buttons, and a bar shows this month's free downloads and what the basket takes of them.
- Files are shown with their picture.
- A request has a name, "4 files from Family photos", dates in words, a line of four steps (Requested, Restoring, Ready, Downloaded), and one thing to do next. A ready request is on top of the Restore page.
- The download moves on without reloading the page (htmx), and ends with a button that shows the files in the Finder or in File Explorer.
- Files whose restored copy ended, or that S3 refused, go back to the basket with one button. Nothing is requested before the price is shown.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `restore-requests`: the Restore page, confirmation by the priced button, names and steps, back to the basket.
- `restore-downloads`: live progress, states in words, showing the folder.

## Impact

- `core/restore.py` (`basket_name`, `standing`), `core/browse.py` (`by_key`), `web/restore.py`, templates, style sheet, tests, README, CHANGELOG. No new dependency and no new AWS call. The commands stay as they are, with their question or `--yes`.
