# Proposal

## Why

The maintainer wants to choose where files go in the archive as a folder path, not as a "collection" of one level (2026-12-25): "photo" plus the folder "2016" of the computer gives `photo/2016`, in the catalog and in the S3 key.

## What Changes

- The page, the phone, the terminal and the guide say **folder** where they said collection. An archived collection is simply a folder at the top. Nothing stored changes.
- The archive form takes a folder path of any depth (`photo/mobile`, with or without a slash at its ends).
- **Keep the name of the folder**, ticked at first, adds the name of the chosen folder at the end. The line below the field shows the whole path at each key press, and whether that folder is new.
- Suggestions: every folder of the archive whose path contains the typed text, 8 at most, those with the text in their own name first, and how many more there are.
- A folder archived before gets the path it went to last time.
- The review says which files get a number because another file has their name there, and which are already in the archive elsewhere.
- `icedepot archive` and `icedepot report`: `--folder PATH` and `--no-keep-name`. `--collection NAME` still works and means what it meant.
- The phone's page has the same field, without the tick: photos have no folder on the phone.

## Decisions

- **No new bucket layout and no new catalog version.** A key is `data/<path of the folder>/<path in the folder>`. The catalog keeps the first part of that path as `collection` and the rest as `rel_path`, as it did for `data/photos/2016/a.jpg` archived from the folder `photos`. So rebuild, moves, deletes, restores, the audit and an IceDepot from before this change read the new keys as they are.
- **The path a file has on the computer and the path in the archive are now two things.** `plan.place` turns the first into the second, in the plan, the upload, the duplicates and "safe to delete".
- **The run records the whole path** in `batches.collection`, a text with no rule on it, so the next archive of that folder finds it. An older IceDepot fills it in the form and refuses it because of the `/`: nothing goes to a wrong place.
- **A saved review keeps the whole path** in its `collection` column, so reviews from before mean the same.
- **Eight suggestions.** Lists of 5 to 10 can be read without scrolling, and eight fit on a phone above its keyboard with little scrolling. Typing one more letter is quicker than a longer list.
- **Chosen files keep the name of their folder too**, when the box is ticked, so archiving the whole folder later finds them.
- **Capital letters:** S3 keeps `Photo` and `photo` apart, Mac and Windows do not. The page offers the one that is there; it does not decide.
- **A file that is already in the archive is not stored twice and does not appear in the new folder.** It stays where it is shown, and its page names the other path. The review says so and points to Move, which changes the place without a cost.
- **The field needs a script for the suggestions and the live line.** Without it the form still works, and the review shows the path before anything is uploaded.

## Impact

- New `core/destination.py`; `core/plan.py`, `archive.py`, `report.py`, `chunks.py`, `archive_job.py`, `reviews.py`, `search.py`; the archive, library, folders, home and phone pages; `static/folder-field.js`; the commands `archive`, `report`, `search`, `folders`, `restore`, `photos`. No new dependency.
