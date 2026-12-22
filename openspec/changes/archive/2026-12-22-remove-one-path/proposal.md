# Proposal

## Why

A file found in several places is stored once, and the archive records every place. There is no way to take one place out of the records: `icedepot delete` removes the archived content, for all of them.

## What Changes

- `icedepot remove-path KEY PATH` and a button on the delete page remove one of the other paths of an archived file. The file, its thumbnails and its remaining paths stay. It needs no admin role: nothing under `data/` is touched.
- A small record under `_deletions/` names the removed path, so a catalog rebuild or a merge with another computer leaves it out. An archive run after the removal records the path again.
- The path the file is stored under cannot be removed on its own: it is the file's name in the bucket. IceDepot says so.

## Capabilities

### New Capabilities

- `remove-path`: remove one recorded path of an archived file.

## Impact

- `core/remove_path.py` (new), `core/deletions.py`, `core/rebuild.py`, `core/catalog.py`, `cli/remove_path.py` (new), `web/delete.py` and its page, README.
- Older IceDepot versions read the record as a deletion of nothing, so a merge made by one of them can bring the path back.
- No new dependency and no change to the setup stack: the everyday role already writes `_deletions/`. Safety rules unchanged.
