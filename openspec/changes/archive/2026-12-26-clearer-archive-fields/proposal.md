# Proposal

## Why

On the archive form, "Folder or file to archive" and "Folder in the archive" both say "folder" and "archive", so it is hard to tell which one is on the computer. The box "Keep the folder's name at the end" has to be read twice, and "Saved in" sounds as if it was done already. The maintainer asked for clearer names, and to see the typed folder and the name that is added as one path, on one line (2026-12-26).

## What Changes

- The first field is called "On your computer: folder or file to archive", the second one "Save it in this IceDepot folder", with a light example.
- The box moves next to the second field, after a slash, with the name of the chosen folder: `Trips` / ☑ `2019 Ski week`. The two read as the path that they make. With the box not ticked, the name is dimmed and crossed out. On a narrow screen, or with a long name, it goes on the next line.
- The line below says "Will be saved in **Trips / 2019 Ski week**", and keeps the "New folder" badge. The review says the same when there is something to upload.
- The phone page, the help and the guide use the same words.

## Decisions

- **Screen readers hear what the box does** ("Put it in its own subfolder, 2019 Ski week"): crossing out is only seen. With a mouse, the same words show when the pointer rests on the box.
- **Long names wrap, and are not cut**: two folders can differ only at the end of their names.
- **Without JavaScript the line cannot follow** what is changed on the page, so the page says so there, and that the review shows the folder before anything is uploaded.
- **The line always shows where the form sends the files**, also after a cancelled folder dialog and after the Back button. Safari answers nothing to the page while the dialog is open, so the page asks again.
- Spaces around the slashes are only how the line shows the path. What is typed, stored and sent does not change.

## Impact

- `templates/_folder_field.html`, `archive.html`, `archive_run.html`, `folder-field.js`, `icedepot.css`, `web/folder_field.py`, the labels in `web/archive.py` and `web/phone.py`, the help and the guide with its pictures. No change in core, the commands, the catalog or the bucket. No new dependency.
