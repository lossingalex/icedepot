# Proposal

## Why

The page of a folder that is read or uploaded was cramped: the title, the path, the steps, the ring and four lines of text sat close together, and the way back to the list was a plain link ("Your list, 1 other folder"). Now that several folders are read side by side, the page also said nothing about the others.

## What Changes

- The page of a folder starts with a header over the whole width: a back button to the list, the path to the page, the title with the folder's path, and a button to add a folder.
- Below it, the folders of the list next to this one, each with its state and how far it is, as links. They move by themselves.
- The progress has a card of its own: a bigger ring, one big number, the other numbers in labeled rows, then the buttons. What the step does is said under it.
- Numbers of files have a thousands separator there, in the menu and on the review.
- The header is one template with one block of styles, so other pages inside a page can use it.

## Not in this change

- The archive page with the list and the form, but for the steps, which now use the width of the page.

## Impact

- `web/review_list.py`, `web/archive.py`, templates and the style sheet. No new dependency, no AWS call.
