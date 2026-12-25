# Proposal

## Why

The final audit of `main` (2026-12-25) found three medium faults, seven low ones and eight small points. The three medium ones do not delete anything themselves, but their words can lead a person to delete the last copy of a file. The maintainer asked for one round of fixes, in one pull request.

## What Changes

- **"Safe to delete" after a delete on another computer.** The page of an archived folder and its note sync the catalog before they say what is safe. When that is not possible, they say how old the catalog is. The overview syncs again when the last sync is more than 10 minutes old, not once per server run.
- **Photos deleted from the archive** are still in the Photos album "IceDepot: archived". The delete pages, `icedepot delete` and the guide now say to take them out.
- **The first page** no longer says that a folder is archived after an upload that was stopped or left files out, or after the folder was deleted from the archive. The reminder of an upload that was cut off stays until that same folder is archived again.
- A connection that ends while the role is asked for, or an answer that is not from AWS, is said in a sentence instead of a bare error.
- A page that refreshes itself says so when IceDepot does not answer any more.
- One file that S3 refuses to restore no longer holds back the email for the others.
- Files that left the archive leave the restore basket.
- A picture is opened only in the formats IceDepot knows, and ffmpeg reads only real video formats.
- Python 3.11.5 is the oldest version, so that the lock file can hold the fixed version of soupsieve with a current Beautiful Soup. The dependency audit in CI also checks the packages of the extras and of other systems.
- The archive page suggests collections as Folders shows them.
- Small points: saving two settings at once, one odd address, the contrast of two links, five documents.

## Decisions

- **The page waits 5 seconds for the sync at most**, and opens in any case. An upload under way refuses the sync; the page says so with the age of the catalog.
- **Only a sync that began after the page was asked for counts.** One that was already going on may have looked before the other computer's delete.
- **The page does not sync at each refresh of its own**, only when a person opens it or asks for the note.
- **IceDepot does not change the album.** It says what to do. Taking photos out would be a new write in Photos, and is not needed to be safe.
- **A photo counts as one of the import** when its run was one of the import's own folders, or its collection is `apple-photos`.
- **The marker of a file that failed** is written only when other files of the basket will send an event. It is removed before the file is asked for again: an empty object of IceDepot's own under `_restores/`, named in the test of all bucket deletes. The basket file is never written twice, because the email function keeps the first one in memory.
- **A catalog that knows nothing of the bucket takes nothing out of the basket:** on a new computer it is only not synced yet.
- **Old catalog copies** (`catalog-before-sync-*.sqlite`) are not removed: that would be a new exception to safety rule 2, for the maintainer to decide. The guide names them and their size.
- **No new dependency.** The lock file moves to fixed versions; the script for pages without an answer is a small one of IceDepot's own.

## Not in this change

- A list of the photos in the album that are no longer archived, or an option to import them again.
- A page that does not refresh itself shows what was true when it was opened, also after IceDepot has stopped.
- What the audit report lists as known and left as it is.

## Impact

- `core`: `sync`, `report`, `archive`, `catalog`, `photos_import`, `archive_delete`, `auth`, `restore`, `media`, `browse`, `config`, `aws_login`, `health`. `cli`: `main`, `delete`, `restore`. `web`: `catalog_sync`, `archive`, `overview`, `review_list`, `restore`, `delete`, `settings_page`, `setup`, templates, `icedepot.css`, new `answers.js`.
- `pyproject.toml`, `uv.lock`, `ci.yml`. Replaces Dependabot's PR 54, which would have installed a Beautiful Soup of 2018.
- One or two small S3 requests more each time the page of an archived folder is opened. No change to the setup template, the bucket layout or the catalog version.
