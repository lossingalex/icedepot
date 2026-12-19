# Design

## One variant name per size

A preview's variant name is part of its key (`_thumbs/<sha[0:2]>/<sha>/<variant>.<ext>`), and `put_thumbnail` never overwrites a key: it keeps what is there because "the key is the content's SHA-256, so it shows the same picture". Keeping the name `p1600` for a 512 px picture would break that promise (a key would no longer say its size) and would make the share file name `IMG_1 (p1600).webp` wrong. So each size or length gets its own name. `clip480` keeps its meaning (10 seconds, 480p), so the 10-second choice makes the same clips as before.

## Readers take the best stored variant

Readers never assume a variant: they pick from what the catalog records, in this order.

- Still of a photo: `p1600`, `p1024`, `p512`, then `s256`.
- Still of a video: `poster`, then `s256`.
- Clip: `clip480`, then `clip480-5s`.

If a content somehow has two sizes (the same content archived before and after the change), the larger is shown and both are deleted with it.

## Choices

`media.Previews` gains `photo_size` (512 or 1024) and `clip_seconds` (5 or 10), checked when made. `photos` and `clips` stay the on/off switches. The Apple Photos import uses the defaults.

## PDF pages in a separate process

PDFium is C++ parsing files from anywhere. A crash or a hang inside the archive process would stop a run that is copying someone's only copies, so the page is drawn by `python -I -m icedepot.core.pdf_page PATH SIZE`, with `sys.executable` (the same environment IceDepot runs in), `-I` (no environment variables, user site or current folder), and the 120-second limit used for ffmpeg and Quick Look. The child writes a PNG to standard output and exits with a status the parent turns into a reason (cannot be read, password, no page). The parent opens that PNG with Pillow, as PNG only, and makes the WebP variants itself, so the variants come from the same code as photos.

A PDF's media record has kind `other` (the catalog's kinds stay photo, video and other) and the file date, so searches and type filters are unchanged. Readers pick a PDF's still as for a photo.

## Icons

`core/file_icons.py` maps extensions to ten icon names; the template shows `/static/icons/<name>.svg`. The SVGs are drawn for IceDepot (a page with a coloured label), hold no script or outside link, and a test keeps the list and the files in step.

## Estimate sizes

Measured sizes are about 30 KB for a 512 px WebP, 90 KB for 1024 px, 200 KB for 1600 px, 1 MB for a 5-second clip and 2 MB for a 10-second clip. The estimate counts them high, as before: 100 KB, 250 KB, 1.5 MB and 3 MB.
