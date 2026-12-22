## Why

The M5/M6 audit (`reviews/m5-m6-audit.md`, finding M1) found that the album step calls `PhotosAlbum(album).add_list(photos)`, a method osxphotos 0.78.3 does not have (it has `add`, `update`, `append`, `extend` and `photos`). The test fake defines `add_list` and CI never installs the `apple-photos` extra, so nothing caught it. On a real Mac every import ends with an error that sends the user to the Automation setting, no item ever reaches the album, and since items are skipped only once they are in it, every later run exports and archives the same first chunk again.

The RAW and burst gaps this would expose (audit H2) are fixed by the change before this one.

## What Changes

- The album step adds the items with `PhotosAlbum.update`, then reads the album back with `PhotosAlbum.photos()`. Items that are not in the album afterwards (osxphotos silently skips shared and unsaved "Shared with you" items, and only logs other failures) are listed with the reason, only the items really added are counted, and the command exits with a non-zero status.
- The error text no longer always blames the Automation permission: it says what failed and names that setting as one possible cause.
- The fake osxphotos in the tests has only the names osxphotos has. A new test, run on macOS CI with the extra installed (skipped elsewhere), checks every osxphotos name the adapter uses: modules, classes, methods, `ExportOptions` fields, `PhotoExporter.export` parameters and the `PhotoInfo` and `ExportResults` attributes.

- Two low findings of the same audit in the same step: the edits of an edited item are exported as its `.AAE` file and named in the output (L1), and items that failed go after the others on the next run (L6), remembered in `photos-import-failed.json` in the app data folder.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `apple-photos-import`: the album step reads the album back and lists items Photos did not take; edits are kept; failed items are tried last.
- `quality-checks`: the macOS workflow also installs the `apple-photos` extra and checks the osxphotos names the adapter uses.

## Impact

- `integrations/apple_photos.py`, `core/photos_import.py` (`PhotosLibrary.add_to_album` returns the items not added), `cli/photos.py`, `tests/photos_fakes.py`, `tests/unit/test_apple_photos_adapter.py`, a new `tests/unit/test_osxphotos_names.py`, `.github/workflows/macos.yml`, CHANGELOG.
- No new dependency: the extra already exists; CI installs it on macOS only.
- Still not tried on a real Photos library: the maintainer should try one small album on a Mac before relying on it.
