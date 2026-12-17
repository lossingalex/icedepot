## Why

The thumbnails piece added `pillow-heif` and `imageio-ffmpeg` as required dependencies. Their wheels ship GPL code (x265 in `pillow-heif`, a GPL build of ffmpeg in `imageio-ffmpeg`). IceDepot is Apache-2.0 and the maintainer wants the default install to carry no GPL code at all, so that a future packaged app takes on no GPL duties.

## What Changes

- **BREAKING (dependencies):** `pillow-heif` and `imageio-ffmpeg` are no longer required. The default install is Pillow plus the existing pure-Python and AWS packages, with no GPL package.
- Video and HEIC metadata (capture date, size as shown, duration, camera, place) is read from the file's own boxes in pure Python (`core/bmff.py`), on every system, with no outside program. Capture dates no longer need ffmpeg.
- macOS: HEIC and video thumbnails come from the system's own Quick Look (`qlmanage`), which writes a PNG into a private temporary folder that is removed right after. Nothing is bundled.
- Windows and Linux: HEIC photos get no thumbnail for now. Videos get a poster only when an ffmpeg is found: one on the PATH that the user installed, or the one from the new optional `video` extra (`uv sync --extra video`, which installs `imageio-ffmpeg`). Without it the video is archived with no preview, and the summary says how to add one.
- The archive summary points to a new "Limitations" section of the README when a file has no preview because of these limits.
- `NOTICE` and step 11 of `docs/going-public.md` describe the new state. `docs/SPEC.md` is updated for the new plan.
- Any future bundled installer (Mac or Windows app) must not include the `video` extra.
- `pillow-heif` and `imageio-ffmpeg` stay as development dependencies only, to generate HEIC and video test fixtures. Development dependencies are never installed for users.

## Licensing check

- Default install (`uv sync --no-dev`): no GPL or LGPL package (checked with pip-licenses, the same check as CI).
- Pillow (MIT-CMU) stays. Its wheels bundle no GPL library. Pillow can use a FriBiDi library (LGPL) for complex text layout when one is installed on the system; it is loaded at run time, not shipped, and IceDepot draws no text. FreeType in Pillow's wheels is dual-licensed (FreeType License or GPL), used under the FreeType License.
- The `video` extra installs `imageio-ffmpeg` (BSD-2-Clause) whose wheels include a GPL build of ffmpeg, run as a separate program. It is opt-in only.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `thumbnails`: photo thumbnail (HEIC on macOS only), video poster (Quick Look on macOS, the user's ffmpeg on Windows and Linux), media metadata read from the file itself, temporary files of system tools.
- `packaging`: no GPL dependency in the default install; the `video` extra.
- `open-source-readiness`: a Limitations section in the README.

## Impact

- Code: new `core/bmff.py`; `core/media.py`; `cli/main.py` (one hint line in the archive summary).
- Dependencies: two required dependencies removed; one optional extra `video` (`imageio-ffmpeg`) added; `pillow-heif` and `imageio-ffmpeg` moved to the development group. No new package.
- Docs: `README.md`, `NOTICE`, `docs/going-public.md`, `docs/SPEC.md`, `CHANGELOG.md`.
- The cost estimate still counts a thumbnail for every photo and video, so on Windows and Linux it is an upper bound.
- No IAM change. The five safety rules hold: local files are only read, system tools write only to a private temporary folder, and no network call is made (ffmpeg may open local files and pipes only).
- Not checked on a real Mac yet: Quick Look is faked in tests. The maintainer can check it with `icedepot archive` on a folder with a HEIC photo and an iPhone video.
