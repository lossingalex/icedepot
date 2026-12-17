# Proposal

## Why

`icedepot archive` uploads, verifies and reports, and shows the cost first, but nothing in the bucket can be seen without a restore. `docs/SPEC.md` asks that every photo and video get a thumbnail in S3 Standard and that the app read media metadata such as the capture date (4.2, 5.1 step 5, 6, 7 and 8). The M1 roadmap (14) lists "thumbnails (photos, HEIC, video posters)"; photo previews and video clips come with M2. Earlier pieces carried this to "the thumbnail piece", which is this change.

## What Changes

- New core media step, run for each file just before it is uploaded. It only reads the file:
  - Photos (JPEG, PNG, HEIC/HEIF, WebP, TIFF): a 256 px grid thumbnail in WebP, turned upright from the EXIF orientation, with no EXIF or GPS data in it. Capture date, width, height, camera, lens and GPS position from EXIF.
  - Videos (MP4, MOV including iPhone HEVC, M4V): one frame, taken through the ffmpeg program bundled with imageio-ffmpeg, as a 640 px poster and a 256 px grid thumbnail in WebP. Capture date, duration, width, height, camera and GPS position read from ffmpeg's description of the file. ffmpeg runs as a separate program on local files only.
  - When a file has no capture date of its own, the date is its modified time, marked as coming from the file.
  - A thumbnail that cannot be made never stops the archive: the file is archived, and the summary says which thumbnails were not made and why. When ffmpeg cannot be started, videos get no poster and their date falls back to the file's.
- Uploads:
  - Originals get the object metadata `icedepot-captured` when the file has its own capture date.
  - After an original is verified, its thumbnails go to `_thumbs/<sha256[0:2]>/<sha256>/s256.webp` and `poster.webp` in `STANDARD`, with a CRC64NVME checksum, never overwriting. A thumbnail already there (same content found before) is kept and used. Identical files share one set of thumbnails.
  - The batch manifest's object lines add the media metadata and the thumbnails, so a later catalog rebuild finds them.
- Catalog version 3: new tables `media` and `thumbs` (SPEC 8), filled for every verified photo and video.
- Cost estimate: thumbnails are counted. Each photo adds one S3 Standard upload and up to 50 KB, each video two uploads and up to 200 KB, at a new S3 Standard PUT rate per region in `prices.json` (checked 2026-12-17). The 180-day minimum stays on the Deep Archive part only, since S3 Standard has none.
- `icedepot archive` prints how many thumbnails were made and lists the files whose thumbnails were not made, with the reason.

## Not in this piece

- Photo previews (`p1600.webp`) and video preview clips (`clip480.mp4`): M2, with the lightbox and clip player.
- Thumbnails for files archived before this change: the catalog rebuild piece, or a later command, can fill them.
- Place names from GPS, RAW thumbnails (M4) and PDF first-page thumbnails.
- Any web page; the dry run makes no thumbnails.

## Capabilities

### New Capabilities
- `thumbnails`: which files get thumbnails, how they are made, the media metadata read from each file, and where thumbnails are stored.

### Modified Capabilities
- `archive-upload`: `icedepot-captured` on originals, thumbnails uploaded after verification, media and thumbnails in manifest lines.
- `catalog`: version 3 with the `media` and `thumbs` tables.
- `cost-estimate`: the S3 Standard PUT rate and thumbnail uploads and storage in the estimate.
- `command-line`: thumbnail counts and failures in the archive summary; the estimate no longer says thumbnails are left out.

## Impact

- New `src/icedepot/core/media.py`; changes to `core/archive.py`, `core/storage.py`, `core/catalog.py`, `core/cost.py`, `core/prices.json`, `cli/main.py`, `README.md` and `NOTICE`.
- New dependencies, all named in `docs/SPEC.md` (6 and 13):
  - `pillow` (MIT-CMU): image decoding, resizing and WebP output.
  - `pillow-heif` (BSD-3-Clause): HEIC/HEIF photos, from prebuilt wheels for macOS (Intel and Apple Silicon), Windows and Linux.
  - `imageio-ffmpeg` (BSD-2-Clause): a bundled ffmpeg program for video posters and metadata, run as a separate process.
  The pillow-heif wheels include libheif, libde265 and x265, and imageio-ffmpeg includes an ffmpeg build; these are installed as separate packages, not copied into IceDepot. `NOTICE` says so.
- No AWS permission or setup stack change: `IceDepotUser` can already write anywhere in the bucket, and `_thumbs/` already has its lifecycle rule.
- Safety rules: rule 2 holds (local files are only read; ffmpeg reads the file and writes the frame to a pipe, no temporary file). Rule 3 holds (nothing under `data/` is overwritten; thumbnails are written with the same "only if absent" condition). Rule 5 holds: ffmpeg is told to open local files and pipes only, never a network address. Thumbnails carry no EXIF or GPS data.
- `docs/SPEC.md` is unchanged: this piece follows 4.2, 5.1 step 5, 6, 7 and 8 as written, and leaves previews and clips to M2 as section 14 does.
