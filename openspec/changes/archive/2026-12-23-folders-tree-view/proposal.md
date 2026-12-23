# Proposal

## Why

The Folders page has two weak points:

- Inside a folder, the only way back is the small word "Folders" above the title. It does not look like a way back, and it does not say where you are.
- There is one display, large pictures. To see how an archive is organized, or to go from one folder to another that is not next to it, you go up and down one page at a time.

## What Changes

- A proper header on every folder page: a button back to the folder above, with its name, the whole path as links, the folder's name, how many files and folders it holds and their size, and the page's buttons on the right.
- Two displays, chosen with a switch in the header:
  - **Thumbnails**: large pictures, as today.
  - **Tree**: all the folders of the archive on the left, as in the Finder or Windows Explorer, and the content of the chosen folder on the right, one line per file with a small picture, its date and its size. An arrow opens a folder in the tree without leaving the page.
- The display chosen is kept for the next folders and the next visit, in a cookie of the local page.
- Ticking files, the restore basket, the viewer and the pages of 200 files work the same in both.

## Not in this change

- Moving files or folders. How a move works is a decision of its own; the tree shows every folder of the archive at once so that a move can be added to it later.
- Sorting the lines by date or size: the library does that.
- No terminal command: `icedepot folders` already prints the same lists, and the display is a matter of the page.

## Impact

- `core/browse.py` (the folders of the tree), `web/browse.py`, the templates of the folder pages and the style sheet. The new requests only read the local catalog. No new dependency, no AWS call.
