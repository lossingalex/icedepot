## Why

The M5/M6 audit (`reviews/m5-m6-audit.md`, finding H2) found two parts of a Photos item that the import never exports, while the item still goes into the album "IceDepot: archived" for the user to delete:

- the RAW file of a RAW+JPEG pair: osxphotos exports it only with `raw_photo=True`, which the import does not set. Photos treats the pair as one photo, so deleting it there removes the RAW for good, from iCloud too.
- the burst frames the user did not pick: osxphotos' `PhotosDB.photos()` leaves them out, so they are never selected or exported. What deleting a burst in Photos does to them is not documented; they must be treated as lost.

Nobody hits this today only because the album step always fails (audit M1, fixed next). It must be fixed first.

## What Changes

- The export of a RAW+JPEG pair also writes the RAW file, beside the JPEG with the same name before the extension. An item with a RAW file is exported in full only when both files were written; otherwise it is listed with the reason and left out of the album.
- Burst items whose other frames Photos keeps hidden are not selected. The command says how many were left out and why, and how to archive them another way. They stay in Photos and are never put in the album.
- The dry run counts RAW+JPEG pairs and bursts left out.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `apple-photos-import`: selection leaves out bursts with hidden frames; an export of a RAW+JPEG pair holds both files; the album needs every part, RAW included; the dry run counts them.

## Impact

- `core/photos_import.py` (`PhotoItem.has_raw`, `PhotoItem.burst`, `split_bursts`, `_missing_part`, `Summary`), `integrations/apple_photos.py` (`raw_photo=True`, the two flags), `cli/photos.py` (messages), tests with fakes, README, CHANGELOG.
- Not tried on a real Mac: the osxphotos names used (`PhotoInfo.has_raw`, `burst`, `burst_photos`, `burst_selected`, `burst_key`, `ExportOptions.raw_photo`) were checked in the source of osxphotos 0.78.3, the version `uv.lock` pins.
- No new dependency. Safety rules unchanged; rule 2 gets safer (fewer items in the album the user deletes from).
