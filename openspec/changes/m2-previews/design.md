## Context

Thumbnails (M1) are made by `media.prepare` before a file's upload and stored by `archive._Run` once the original is verified. Previews follow the same path, so the upload order, the "never overwrite" rule and the "a thumbnail never stops an archive" rule carry over unchanged.

## Decisions

- **Variants.** `p1600` (photo, WebP, longer side at most 1600 px, quality 80, no EXIF) and `clip480` (video, MP4). Video posters stay the still for videos: a video gets no `p1600`.
- **Photo preview from the same decode.** A JPEG is drafted at 1600 px instead of 512 px when previews are on, then both sizes are made from one upright picture. HEIC on macOS asks Quick Look for 1600 px and makes both sizes from it.
- **Clip with ffmpeg (Windows, Linux).** `-protocol_whitelist file,pipe`, input `file:<path>`, first 10 s, video scaled so the shorter side is at most 480 px (even sizes), `yuv420p`, AAC 96 kb/s stereo when the video has sound, `-map_metadata -1`, `-movflags +faststart`. The output goes to a private temporary folder (MP4 with fast start needs a seekable file), is read, and the folder removed. H.264 encoders are tried in order: `libx264`, `libopenh264`, `h264_mf` (Windows), `h264_videotoolbox`, since a user's own build may lack x264. The first that gives a valid MP4 wins.
- **Clip on macOS.** `/usr/bin/avconvert --preset Preset640x480 --source <file> --output <temp>/clip.mp4 --start 0 --duration 10`. Apple's converter is part of macOS, so nothing to install. Its sharing metadata filter is left on (it removes location data). Only tested with a fake runner in CI: to check on a real Mac.
- **Checks on a clip.** Not empty, starts with an `ftyp` box, at most 20 MB; otherwise it is dropped with a reason.
- **Choices.** `media.Previews(photos=True, clips=True)` is passed from the CLI flags or the page's boxes to the job, the estimate and `prepare`. Default on: the estimate shows what they add (about 2.5 MB per video in S3 Standard, cents per month).
- **Results.** `FileResult.previews` and `preview_problem` are kept apart from thumbnails, so thumbnail counts and messages do not change. A preview reason that repeats the thumbnail's (no ffmpeg) is not listed twice.
- **Storage.** `storage.put_thumbnail` handles every variant: `.webp` with `image/webp`, or `.mp4` with `video/mp4` for `clip480`. Same conditional write and CRC64NVME checksum.
- **Viewing.** `core/previews.py` finds a variant of a SHA-256 in the catalog (with the object's bucket), keeps a local copy in `<data dir>/previews/<sha[0:2]>/<sha>/<variant>.<ext>`, and downloads it from S3 when missing (to a temporary name, then renamed). The web route validates the SHA-256 and variant, serves the cached file with `FileResponse` (byte ranges), and connects to AWS once, lazily, only on a cache miss. It refuses an object in another bucket than the signed-in one.
- **No schema change.** Only a read query is added to the catalog, so the catalog work of other M2 pieces does not conflict.

## Risks

- `avconvert` options and output were not run on a real Mac in CI. Listed in the PR as untested.
- A user's ffmpeg without any H.264 encoder gives no clip; the reason says so.
