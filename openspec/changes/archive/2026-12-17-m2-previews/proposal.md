## Why

M2's exit criteria include playing video previews without a restore. Today an archived photo gets only a 256 px grid thumbnail and a video only a poster, so nothing can be looked at in more detail than a grid square, and videos cannot be watched at all without restoring the original from Deep Archive (up to 48 hours). SPEC 4.2 and 7 already plan two more variants in normal S3 storage: a 1600 px photo preview (`p1600.webp`) and a short 480p video clip (`clip480.mp4`).

## What Changes

- Each archived photo also gets a 1600 px WebP preview, made with the grid thumbnail (Pillow; HEIC through macOS Quick Look, on macOS only, as today).
- Each archived video also gets a preview clip: the first 10 seconds, H.264 MP4, at most 480 pixels on its shorter side, with AAC sound and no metadata. On macOS it comes from Apple's own converter (`avconvert`); on Windows and Linux from an ffmpeg the user installed (or the opt-in `video` extra), as for posters. No ffmpeg is bundled and no GPL or LGPL dependency is added.
- Both are on by default and can be turned off per archive: `icedepot archive --no-previews` (photos) and `--no-clips` (videos), and two boxes on the archive page.
- Previews are stored like thumbnails, in `_thumbs/<sha[0:2]>/<sha>/` in `STANDARD`, only once the original is verified, never overwriting. A preview that cannot be made or stored never changes the file's outcome.
- The cost estimate counts the previews it will make.
- A local preview cache in the app data folder, a `preview` command that fetches the preview of an archived file, and a web route `/previews/<sha256>/<variant>` that serves a thumbnail or preview from the cache or the bucket (byte ranges supported, so browsers can play clips). The gallery and lightbox of M2 build on this route.
- The archive summary gives the number of previews made and the files that got none, with the reason.

## Capabilities

### New Capabilities

- `preview-viewing`: the local preview cache, the `/previews/` route and the `preview` command.

### Modified Capabilities

- `thumbnails`: photo preview, video preview clip, preview choices per archive, where previews are stored, temporary files of the clip tools.
- `cost-estimate`: previews counted in the estimate.
- `command-line`: `--previews/--no-previews` and `--clips/--no-clips` on `archive`, previews in the summary and the estimate, the `preview` command.
- `archive-page`: preview choices on the archive form.

## Impact

- Code: `core/media.py`, `core/archive.py`, `core/archive_job.py`, `core/cost.py`, `core/storage.py`, `core/catalog.py` (one read query, no schema change), new `core/previews.py`, `cli/main.py`, `web/app.py`, `web/archive.py`, archive form template.
- Docs: README Limitations (clips need macOS or a user-installed ffmpeg), `docs/SPEC.md` unchanged in plan (4.2 and 7 already describe these variants; the macOS clip tool is named in 6).
- No new dependency, no IAM or bucket policy change (`_thumbs/` writes are already allowed). The five safety rules hold: previews only read local files, the clip tools write only into a private temporary folder that is removed right after, and nothing under `data/` is written by this change.
