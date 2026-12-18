## Context

See proposal.md for why. The adapter (`integrations/apple_photos.py`) builds `PhotoItem`s from `PhotosDB.photos()` and exports each with `PhotoExporter.export(folder, filename=..., options=ExportOptions(...))`. `core/photos_import._missing_part` decides whether an export is complete from the files written: today it only knows Live Photos. The checks below were read in osxphotos 0.78.3 (wheel hash matches `uv.lock`), not run.

## Goals / Non-Goals

**Goals:**
- No item goes into the album while part of it is not in the archive.

**Non-Goals:**
- Archiving the hidden frames of a burst. That needs a separate export of each frame with its own name and checks on a real Mac; until then, bursts are left in Photos and named.
- Edits without `--edited` (audit L1) and Live Photo delete from the gallery (L2).

## Decisions

1. **RAW.** `ExportOptions(raw_photo=True)` for the original only (not the edited pass). osxphotos writes the RAW at `dest.parent / f"{dest.stem}{raw_ext}"` (`photoexporter.py:451-470`), so it has the item's stem, and when it cannot get it, it lists it in `results.missing` and writes nothing. `PhotoItem.has_raw = photo.has_raw` ("a RAW+JPEG pair"). `_missing_part` then needs at least two files of the item's stem that are neither the sidecar nor the Live Photo video. Checking by count, not by RAW extension, works for every RAW format and for "Use RAW as Original", where the two roles swap.
2. **Bursts: leave out at selection.** `PhotoItem.burst` is true when `photo.burst` and some frame of `photo.burst_photos` is neither selected, nor the key frame, nor of pick type 0 (the frames `photos()` hides, `photosdb.py:3591-3597`; the pick type is read from `_info`, with no public property, and an unreadable one counts as hidden). `album_decision` also leaves out any burst item, so the rule does not depend on the command calling `split_bursts`. `split_bursts` takes them out after `select`, and the command names how many. Alternative: select them and leave them out of the album. Rejected: they would never reach the album, so every later run would export the same oldest bursts again before anything else (selection is oldest first), and enough of them would stop the import making progress.
3. **Summary.** `Summary` gains `raw` (pairs) so the dry run says how many; the burst count is printed with the selection.

## Risks / Trade-offs

- [The chunk size underestimated RAW pairs: `original_filesize` is the JPEG's, and a RAW is often 3 to 6 times bigger] → `PhotoItem.size` adds the RAW: `os.path.getsize(photo.path_raw)` when it is on the Mac (a stat, nothing changed), else `RAW_SIZE_GUESS` (6) times the JPEG. So a chunk and its free-space check (1 GB margin) count it.
- [A burst with no hidden frame left (every frame selected or deleted)] → it is not left out: each frame is an item of its own, archived and added like any photo.
- [Not tried on a real Mac] → the fake library now mirrors the two flags; the audit's M1 follow-up asks for one small real run.
