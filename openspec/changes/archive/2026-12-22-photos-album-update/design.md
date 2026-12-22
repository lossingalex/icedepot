## Context

See proposal.md for why. `OsxPhotosLibrary.add_to_album` builds `PhotosAlbum(album)` and calls `add_list`. In osxphotos 0.78.3 (`photosalbum.py:96-165`), `PhotosAlbum.update(photos)` skips shared and unsaved syndicated photos without a word, adds the rest through photoscript in groups of 10, and `photos()` returns the album's photoscript `Photo`s. `cli/photos.py` counts every item it passed as added, and `remove_staged_copies` removes the copies of every item in `decision.add`.

## Goals / Non-Goals

**Goals:**
- The album step works with the real osxphotos, and only items really in the album are counted as added.
- A renamed or missing osxphotos name fails CI on macOS.

**Non-Goals:**
- Running against a real Photos library in CI (there is none on the runners).
- Exporting the edited picture by default: it can double the size, so `--edited` stays the user's choice.

## Decisions

1. **`update`, then read back.** `update` is the batch call; `extend` is an alias. After it, `{photo.uuid for photo in album.photos()}` (photoscript uuids, compared up to the first `/` in case a full id comes back). `add_to_album` returns the uuids not found. Alternative: trust `update`. Rejected: it hides shared items and only logs other failures, so the command would count, and clean up the staging copies of, items that never reached the album.
2. **Not added is listed, not hidden.** `cli/photos.py` counts only the items found in the album, lists the others with the reason "a shared item, or one not saved to the library", and exits non-zero. The staging cleanup does not change: it depends on verification in the archive, not on the album, so verified copies are removed as before (a later run exports again what is still not in the album).
3. **Error text.** "Could not add the items to the album 'IceDepot: archived': <error>. If Photos asked for permission, allow your terminal app in System Settings > Privacy & Security > Automation." The error names the real cause first.
4. **Names test.** `tests/unit/test_osxphotos_names.py` with `pytest.importorskip("osxphotos")` checks: `osxphotos.PhotosDB` and `.photos`, `.album_info`; `osxphotos._constants.SIDECAR_XMP`; `ExportOptions` dataclass fields used; `inspect.signature(PhotoExporter.export)` has `dest`, `filename`, `options`; `ExportResults` attributes `exported`, `sidecar_xmp_written`, `error`; `PhotosAlbum.update` and `.photos`; the `PhotoInfo` properties read. The macOS workflow gets one step after `poe check`: `uv sync --locked --extra apple-photos` then that test. The fake in `test_apple_photos_adapter.py` defines `update` and `photos` only.

5. **Edits (L1).** `ExportOptions(export_aae=True)` with the original writes `<name>.AAE` (and `<name>_O.AAE` for portrait originals), listed in `ExportResults.aae_written`. A missing edits file is not a failure: Photos does not always have one, and the original is whole without it. A missing edited version is one when `--edited` asked for it.
6. **Failed items (L6).** A JSON file of uuid and number of failures sets the order only, so losing it is harmless. A count, not a flag, so a few items that always fail cannot block the rest of the failed ones either. When nothing of a chunk was verified (declined, stopped, signed out), only export failures count, unless the chunk is one item.

## Risks / Trade-offs

- [photoscript returns a different uuid form] → compared up to the first `/`; an item not matched is only kept in staging and listed, never deleted, so a mismatch errs on the safe side.
- [The macOS job often gets no runner] → known (ci.md); the step runs whenever the job runs, and the maintainer can re-run it.
