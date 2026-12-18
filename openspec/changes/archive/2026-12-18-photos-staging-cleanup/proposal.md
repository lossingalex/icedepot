## Why

Each run of `icedepot photos import` exports up to 5 GB of copies into a new staging folder. Today IceDepot never removes them, so the user has to delete every chunk folder by hand before the next run, and an unattended series of runs fills the disk. These files are only IceDepot's own temporary copies: the originals stay in Photos until the user deletes them there. The maintainer chose to let IceDepot remove these copies once they are verified in the archive, with a way to keep them, and asked that the originals in the Photos app are never touched.

## What Changes

- At the end of a run, `icedepot photos import` removes the copies it exported in that run from the new chunk folder, for the items whose every file is verified and unchanged in the archive (both the still and the video of a Live Photo). Then it removes the folders this leaves empty, and the chunk folder itself once empty.
- Copies of items that are not all verified stay, and the command lists them. So do other files in the folder, other chunk folders and anything else on disk.
- The cleanup never leaves the chunk folder: it skips links, paths that point outside it, and refuses a folder inside a Photos library.
- `--keep-staging` keeps every copy, as before.
- Nothing in the Photos library is deleted, moved or changed: the only change in Photos is still adding archived items to the album "IceDepot: archived".
- Safety rule 2 gets one named exception for this cleanup, in `CLAUDE.md`, `docs/SPEC.md` and the no-delete test. README and CHANGELOG updated.

## Capabilities

### Modified Capabilities

- `apple-photos-import`: verified staging copies are removed by default; originals in Photos are never touched.
- `quality-checks`: the no-delete test names the staging cleanup as an exception.

## Impact

- `core/photos_import.py` (`remove_staged_copies`), `cli/photos.py` (`--keep-staging`), `tests/unit/test_no_local_deletes.py`.
- Safety rules: rule 2 gains a narrow exception for IceDepot's own exported copies in its own staging chunk folder, only after verification. No other rule changes.
- Not tried on a real Mac: tested with a fake Photos library and temporary folders.
