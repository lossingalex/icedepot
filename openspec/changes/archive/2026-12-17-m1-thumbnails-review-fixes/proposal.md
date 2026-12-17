## Why

The review of the thumbnails piece (m1-thumbnails) found that a run stopped during the thumbnails dropped an already verified file from the manifest, that pictures between Pillow's limit and twice that limit were decoded in full (gigabytes of memory for a small PNG), and a few smaller problems: summary lines printed twice, 16-bit PNGs turned white, palette pictures lost their transparency, and the file date was in UTC, so it could fall on another day than the one the user sees.

## What Changes

- The manifest line of a verified file is kept before its thumbnails are made, so a run stopped by the user still lists it.
- A picture over Pillow's safe size gets no thumbnail and is listed with the reason; JPEGs, which are decoded at a reduced size, are the exception (up to Pillow's hard limit).
- 16-bit grey pictures keep their tones and palette pictures keep their transparency.
- The file date used when there is no capture date is in this computer's time zone, with its offset.
- The archive summary (a bug, no spec change) prints the thumbnail count and the list of files without a thumbnail once.
- A test checks that a HEIC photo with a phone's orientation is turned upright.
- `docs/going-public.md` notes the GPL parts of the `pillow-heif` and `imageio-ffmpeg` wheels as a decision for the maintainer before any packaged app. No dependency changes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `thumbnails`: photo thumbnail (16-bit pictures, transparency), pictures too large for a thumbnail, file date in local time.
- `archive-upload`: the manifest keeps a verified file when the run stops during its thumbnails.

## Impact

- Code: `core/media.py`, `core/archive.py`, `cli/main.py`.
- Docs: `docs/going-public.md`.
- No new dependency, no IAM change. The five safety rules hold: making thumbnails still only reads local files.
