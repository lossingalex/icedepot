# Tasks

- [x] 1.1 `core/archive_delete.py`: groups of files, progress, stop, thumbnails of a file in one request, with tests
- [x] 1.2 `core/place_delete.py`: plan by place, checks, run, with tests (moved files, other places, Live Photos, sync, rebuild, two computers)
- [x] 1.3 `icedepot delete --place`, with tests
- [x] 1.4 The plan page for a folder and for ticked files, the run in the background, its progress and result, with tests
- [x] 1.5 Buttons on the Folders page, in the selection bar and on a file; the page of a file with several places, with tests
- [x] 1.6 Looked at in a browser: light, dark, phone, without JavaScript
- [x] 1.7 Guide, SPEC and CHANGELOG
- [x] 1.8 `uv run poe check` and `openspec validate --all --strict` pass
- [x] 1.9 Review: places hidden by another computer, files moved while the delete runs, a network lost in a group, a key used again after a delete, with tests
- [x] 1.10 Bring in PR 101 and PR 105: a folder made by hand goes with its files
- [x] 1.11 Bring in PR 103: signing out stops the delete of a folder after the files under way
- [x] 1.12 Review: upload runs cut off before their manifest (the manifest that comes later, their objects before the other paths, finished by the sync), with tests
- [x] 1.13 Review: no catalog is saved with a run that has no manifest, a merge stops when S3 does not answer for an object that a path needs, the time of the object decides which file a manifest is about, and the first page keeps its reminder, with tests
- [x] 1.14 Last review: the report after the catalog is saved, a file not verified here completed by a later manifest, copies found by key, no reminder left after an archive run, with tests
