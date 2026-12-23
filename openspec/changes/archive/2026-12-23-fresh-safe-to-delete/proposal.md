# Proposal

## Why

An independent audit of the new archive page found two cases where the page says something that is no longer true:

- "Safe to delete" came from the report made at the end of the upload, and stayed on the page, the list, the overview and in the note as long as IceDepot ran. A file changed or added since, or an archived copy deleted since, did not take it back.
- A review made before the first sign-in shows the prices of the default region. When the person then signed in with another region, the same upload button uploaded at that region's prices without asking.

## What Changes

- The page of an archived folder and its note look at the folder and the catalog again each time they are opened, and say when. No file is read and AWS is not asked.
- The list and the overview do not name files as safe any more: they lead to that page.
- When the folder is gone, or cannot be checked, nothing is called safe.
- A folder goes back to its review when the archive is in another region than the one whose prices were shown.

## Not in this change

- The report still compares size and modified time, as `icedepot report` does.

## Impact

- `core/archive_job.py`, `core/report.py`, `web/archive.py`, `web/overview.py`, `web/review_list.py`, the run page. No new dependency, no new AWS call.
