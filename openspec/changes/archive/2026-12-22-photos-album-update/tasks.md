# Tasks

## 1. Adapter and core

- [x] 1.1 `integrations/apple_photos.py`: `PhotosAlbum.update`, read back with `photos()`, return the uuids not added; new error text. `core/photos_import.PhotosLibrary.add_to_album` returns them. Adapter tests with a fake that has only `update` and `photos` (an item left out, a failure)
- [x] 1.2 `cli/photos.py`: only items found in the album are counted; the others are listed with the reason and the exit status is non-zero. Tests: a shared item, a failure

- [x] 1.3 Edits: `export_aae`, the edited count, a missing edited version is a problem (L1). Tests
- [x] 1.4 Failed items last: `failed_last`, `read_failures`, `save_failures`, `failed_items` (L6). Tests

## 2. CI

- [x] 2.1 `tests/unit/test_osxphotos_names.py` (skipped without osxphotos) and a macOS workflow step that installs the extra and runs it; checked locally that it skips

## 3. Docs and checks

- [x] 3.1 CHANGELOG; `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Review, archive the change, squash merge on green CI.
- Ask the maintainer to try one small album on a real Mac.
