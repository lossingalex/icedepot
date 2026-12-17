# Tasks

## 1. Media without GPL code

- [x] 1.1 Read video and HEIC metadata from the file's boxes in pure Python (`core/bmff.py`); verify with box-built files, ffmpeg and pillow-heif fixtures, and every cut and damaged byte of a file
- [x] 1.2 Make HEIC and video thumbnails with Quick Look on macOS, in a private temporary folder; verify with a faked `qlmanage`
- [x] 1.3 Use the user's ffmpeg (PATH, else the `video` extra) on Windows and Linux; no HEIC thumbnail there; verify with faked tools and a missing ffmpeg
- [x] 1.4 Remove `pillow-heif` and `imageio-ffmpeg` from the required dependencies, add the `video` extra, keep both for development only; verify with an architecture test
- [x] 1.5 Point the archive summary to the README's Limitations when a preview is missing for these reasons; verify in the CLI test

## 2. Docs

- [x] 2.1 Limitations section in the README
- [x] 2.2 Update `NOTICE`, step 11 of `docs/going-public.md`, `docs/SPEC.md` and `CHANGELOG.md`

## 3. Checks

- [x] 3.1 Run `uv run poe check`, the license check on the default install, and `openspec validate --all --strict`
