# Tasks

## 1. Fixes

- [x] 1.1 Append the manifest line before the thumbnails; verify with a test that stops the run in `put_thumbnail`
- [x] 1.2 Refuse pictures over `Image.MAX_IMAGE_PIXELS` (JPEGs excepted); verify with tests in the warning range and for a large JPEG
- [x] 1.3 Keep the tones of 16-bit grey pictures and the transparency of palette pictures; verify with generated PNGs
- [x] 1.4 File date in the computer's time zone with its offset; verify with a fixed zone and with `TZ` set to Sydney
- [x] 1.5 Print the thumbnail lines of the archive summary once; verify in the CLI test
- [x] 1.6 Test that a HEIC photo with orientation 6 is turned upright
- [x] 1.7 Note the GPL parts of the media dependencies in `docs/going-public.md`
- [x] 1.8 Run `uv run poe check` and `openspec validate --all --strict`
