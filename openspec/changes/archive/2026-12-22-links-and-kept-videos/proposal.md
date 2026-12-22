# Links to network folders, and videos that stay

## Why

The pages look at folders named in the catalog only when their path is a plain local one, but a link on the way could still lead to a network folder. And when the video of a Live Photo is stored under a numbered name, or is also another photo's, deleting the photo keeps the video without saying so.

## What Changes

- On macOS and Linux, the links in a path are followed one part at a time before the folder is looked at. A path that leads into a folder where the system connects to other computers is left out, and nothing in that folder is looked at.
- The delete plan, on the page and in the terminal, says when the short video shown with a photo is not deleted with it, and gives the video's key.

## Impact

- Specs: `archive-page`, `archive-delete`
- Code: `web/archive.py`, `core/archive_delete.py`
