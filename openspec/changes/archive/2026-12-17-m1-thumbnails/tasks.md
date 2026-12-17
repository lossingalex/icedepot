# Tasks

## 1. Media and thumbnails

- [x] 1.1 Add `pillow`, `pillow-heif` and `imageio-ffmpeg` to the dependencies, and name them in `NOTICE`
- [x] 1.2 Add `core/media.py`: kind by extension, photo thumbnail (upright, 256 px WebP, no EXIF), EXIF date, size, camera, lens and GPS, file date fallback, size and time checked before and after reading; verify with tests in `tests/unit/core/test_media.py` on generated JPEG, PNG and HEIC fixtures (portrait orientation, GPS, offset, bad dates, damaged file, no EXIF)
- [x] 1.3 Add video posters and metadata through the bundled ffmpeg (frame to a pipe, network protocols off, time limit); verify with generated MP4 fixtures (poster and thumbnail sizes, duration, creation time, ffmpeg not available) and with parser tests on sample ffmpeg output (QuickTime date, location, rotation)

## 2. Storage and catalog

- [x] 2.1 Add `icedepot-captured` to original uploads and `storage.put_thumbnail` (key, `STANDARD`, content type, checksum, never overwrite, taken key kept); verify in `tests/unit/core/test_storage.py` with moto
- [x] 2.2 Add catalog version 3 (`media`, `thumbs`) with `set_media`, `add_thumb`, `media_for`, `thumbs_for`; verify in `tests/unit/core/test_catalog.py` (upgrade from version 2, replace on second record)

## 3. Archive run

- [x] 3.1 Prepare media before the upload, upload thumbnails and record media after verification (found objects too), media and thumbnails in manifest lines, thumbnail problems in the result; verify in `tests/unit/core/test_archive.py` (photo archived, failed upload leaves nothing, thumbnail already there, S3 refuses a thumbnail, damaged photo)

## 4. Cost estimate

- [x] 4.1 Add `standard_put_per_1000` to `prices.json` for the six regions and thumbnail counts and bytes to `estimate()`, with the 180-day minimum on the Deep Archive part only; verify in `tests/unit/core/test_cost.py`

## 5. Command line

- [x] 5.1 Print the thumbnail count and the files without a thumbnail in the archive summary, and the thumbnails included in the estimate; verify in the CLI archive tests
- [x] 5.2 Describe thumbnails and capture dates in `README.md`
- [x] 5.3 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass

## Workflow follow-up

- Review, then archive the change on the same branch before merge.
