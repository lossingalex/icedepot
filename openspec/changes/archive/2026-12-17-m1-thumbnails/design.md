# Design

## Context

See proposal.md for why. What exists: `archive._Run.upload` uploads each planned file with `storage.upload`, then `_record` checks it with HeadObject, marks it verified in the catalog and adds its manifest line. `storage.metadata` builds the object metadata. The catalog has versions 1 and 2 (`objects`, `aliases`, `batches`). `cost.estimate` counts Deep Archive requests and storage from `prices.json`.

## Goals / Non-Goals

**Goals:**
- A thumbnail for every photo and video archived from now on, browsable without a restore, and the capture date for the timeline.
- Never put an archive at risk for a thumbnail: a thumbnail problem is reported, the file is still archived.

**Non-Goals:**
- Previews, clips, RAW, PDFs, place names (see proposal).
- Speed: files are handled one at a time, as the upload already is.

## Decisions

**1. Kind by extension.** Photos: `.jpg .jpeg .jpe .png .heic .heif .webp .tif .tiff`. Videos: `.mp4 .mov .m4v`. Case-insensitive. Anything else is `other`: no thumbnail, no media row. The extension is what the cost estimate can know without reading files, so both use the same test.

**2. `core/media.py`.** `prepare(path, size, mtime_ns) -> Prepared` reads one file and returns its `Media` (kind, capture date and where it came from, width, height, duration, camera, lens, latitude, longitude) and its thumbnails as bytes in memory, keyed by variant, plus a short reason when a thumbnail could not be made. It catches every error of the decoders and of ffmpeg. It checks the file's size and modified time before and after reading; if they changed, it returns no media (the upload then reports the file as changed).

**3. Photos.** `PIL.Image.open` with pillow-heif registered as a plugin. JPEG uses `draft` to decode at a reduced size. `ImageOps.exif_transpose` turns the picture upright, `thumbnail((256, 256))` keeps the aspect ratio, and it is saved as WebP, quality 80, without the `exif` argument, so no EXIF or GPS goes into the thumbnail. Pillow's limit on image size stays on (a "decompression bomb" is reported as a thumbnail problem). Width and height are those of the upright picture. EXIF: `DateTimeOriginal` with `OffsetTimeOriginal` when present, else `DateTime`; `Make` and `Model` joined as the camera; `LensModel`; GPS degrees, minutes and seconds with their N/S/E/W reference, as signed decimal degrees. Text is cut to 100 characters with control characters removed. A date of year 0, before 1900, or more than a year in the future is ignored.

**4. Videos.** `imageio_ffmpeg.get_ffmpeg_exe()` gives the bundled program. One run per video, with a 120 s time limit: `ffmpeg -hide_banner -nostdin -protocol_whitelist file,pipe -ss <t> -i file:<path> -frames:v 1 -f image2pipe -vcodec png pipe:1`. `<t>` is 1 s, or 0 when the first run says the video is shorter than 2 s (that needs a second run, only for such short videos); ffmpeg applies the rotation of iPhone videos itself. The PNG frame becomes `poster.webp` (640 px, quality 75) and `s256.webp`. The description ffmpeg writes to its error stream gives `Duration`, the first video stream's size (swapped for a rotation of 90 or 270 degrees), `com.apple.quicktime.creationdate` (local time with offset) or else `creation_time`, `com.apple.quicktime.make` and `model`, and an ISO 6709 `location`. imageio-ffmpeg has no ffprobe, as SPEC 6 notes. `-protocol_whitelist file,pipe` and the `file:` prefix stop ffmpeg from opening any network address or reading the name as another protocol (rule 5).

**5. Capture date.** Stored as ISO 8601 text: with its offset when the file gives one (`2019-07-14T16:12:33+07:00`), in UTC with `Z` for video `creation_time`, and without offset for EXIF dates that have none (camera's local time). `captured_from` is `exif`, `video` or `file`. The fallback is the file's modified time in UTC, as the scan read it. `icedepot-captured` is set on the original only for `exif` and `video` dates; the modified time is already in `icedepot-mtime`.

**6. Order in the archive run.** `prepare` runs before the original's upload, because `icedepot-captured` goes into that upload. The thumbnails wait in memory (tens of KB) and are uploaded only after the original is verified, so a failed or changed file leaves no thumbnail and no media row. An object found already stored (`FOUND`) gets them too. Aliases need none: their content's thumbnails exist.

**7. Thumbnail upload.** `storage.put_thumbnail(s3, bucket, sha256, variant, data)` writes `_thumbs/<sha[0:2]>/<sha>/<variant>.webp`, `STANDARD`, `image/webp`, metadata `icedepot-sha256` (of the original) and `icedepot-schema`, a CRC64NVME checksum and `IfNoneMatch="*"`. When the key is taken, a HeadObject gives the size of the object there and it is used as is: the key is the content's hash, so it shows the same picture. Any other S3 error is a thumbnail problem for that file; the original stays verified.

**8. Catalog version 3.**
```
CREATE TABLE media (object_id INTEGER PRIMARY KEY REFERENCES objects(id), kind TEXT NOT NULL CHECK (kind IN ('photo','video','other')),
  captured_at TEXT, captured_from TEXT, width INTEGER, height INTEGER, duration_s REAL, camera TEXT, lens TEXT, lat REAL, lon REAL, place TEXT);
CREATE TABLE thumbs (object_id INTEGER NOT NULL REFERENCES objects(id), variant TEXT NOT NULL, key TEXT NOT NULL, bytes INTEGER NOT NULL, PRIMARY KEY (object_id, variant));
```
`set_media` and `add_thumb` replace a row for the same object (and variant), so an object reused after a stopped run is not doubled. `captured_from` is a column SPEC 8 does not list; it lets the timeline tell a real capture date from a file date. `place` stays empty until place names come.

**9. Manifest.** Object lines of photos and videos add `"media": {kind, captured_at, captured_from, width, height, duration_s, camera, lens, lat, lon}` (empty values left out) and `"thumbs": [{"variant", "key", "bytes"}]`.

**10. Cost.** `prices.json` gains `standard_put_per_1000` per region, from the AWS Price List API (`Requests-Tier1`, 2026-12-17): 0.005 in us-east-1, us-west-2, eu-west-1 and ap-southeast-1, 0.0054 in eu-central-1, 0.0055 in ap-southeast-2. For each file to upload that is a photo, the estimate adds one S3 Standard PUT and 50 KB; a video adds two PUTs and 200 KB (s256 plus poster). These sizes are above what the thumbnails usually weigh (about 20 KB and 30 KB, SPEC 7), so the estimate stays on the high side. Thumbnail storage is at the S3 Standard rate with no per-object overhead and no minimum days, so the 180-day minimum is computed from the Deep Archive part only. The printed estimate says how many thumbnails it includes in place of "Thumbnails are not made yet".

**11. Command line.** The per-file line is unchanged. The summary adds "Thumbnails: N made." and a list "Archived without a thumbnail:" with each path and reason. A thumbnail problem does not change the exit status.

## Risks / Trade-offs

- [GPL code in dependencies] → pillow-heif's wheels include x265 and imageio-ffmpeg's include an ffmpeg build; IceDepot depends on these packages but does not copy them, and `NOTICE` names them. The license check in CI reads the packages' own licenses (BSD), which pass. Worth a look by the maintainer before going public.
- [Odd media (Live Photos, unusual containers, very large images)] → any error becomes a thumbnail problem; the archive carries on (SPEC 12).
- [Slower archive] → decoding a HEIC takes a fraction of a second, a video frame about a second; small next to uploading the original.
- [Thumbnails reveal content to anyone with bucket access] → the bucket is private (SPEC 18, open question 2); thumbnails hold no EXIF or GPS.
