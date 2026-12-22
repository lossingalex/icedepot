# Forms name files by their content

## Why

The delete, share and restore forms of the web app named a file by its number in the local catalog. A sync replaces the bucket's records with those of another computer, which numbers its files its own way. When a sync ended while the delete page was open, pressing Delete could remove another file than the one shown.

## What Changes

- Every form that acts on a file carries what the page showed: the file's key, SHA-256 and size. The file is looked up again by its key and must still have that content.
- The delete page also refuses when the files that would go (a photo and the video of its Live Photo) are not exactly those it showed. Nothing is deleted, the page says that the archive changed and shows the files as they are now.
- The share page makes the link for the file it showed, or none. A file of another bucket than the one signed in to is refused before the key is looked up there.
- The tick boxes of the grids and the "Add to restore basket" button work the same way: a file that changed since the page was shown is left out.

## Impact

- Specs: `archive-delete`, `share-links`, `restore-requests`
- Code: `web/shown.py` (new), `web/delete.py`, `web/share.py`, `web/restore.py`, their templates, `core/archive_delete.py` (`fingerprint`)
