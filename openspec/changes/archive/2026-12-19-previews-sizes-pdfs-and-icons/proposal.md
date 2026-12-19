# Proposal

## Why

Photo previews (1600 px) and video clips (10 seconds) are larger than most people need to recognise a photo or a video in the archive, and every byte stays in S3 Standard for as long as the archive lives. The maintainer decided (2026-12-19) to make them smaller by default and let the user pick the larger size per archive:

- Photos: a 512 px preview by default, 1024 px as the other choice.
- Videos: a 5-second 480p clip by default, a 10-second 480p clip as the other choice.

Archives already hold 1600 px previews and 10-second clips, and later runs may use either choice, so one archive will hold a mix. Everything that shows or handles previews must work with any mix.

The maintainer also asked (same day) that PDFs get a picture of their first page, at the size chosen for photo previews, and that every other file shows an icon of its type in the browse pages, with one icon for unknown types. Today such files show only their name.

## What Changes

- Each preview size and clip length gets its own variant name, so a key always says what it holds and a stored preview is never mistaken for another size:
  - `p512` and `p1024`: photo previews (WebP), made from now on.
  - `p1600`: photo previews of earlier runs. No longer made, still served, synced, rebuilt and deleted.
  - `clip480-5s`: the 5-second 480p clip (MP4), new.
  - `clip480`: the 10-second 480p clip, made exactly as before when 10 seconds is chosen.
- The archive's preview choices gain a photo preview size (512 or 1024, default 512) and a clip length (5 or 10 seconds, default 5). Photo previews and clips can still each be turned off.
- Command line: `icedepot archive --preview-size 512|1024` and `--clip-length 5|10`, beside the existing `--no-previews` and `--no-clips`.
- Archive page: under each "make previews" box, two choices with the smaller one selected by default.
- Readers take the largest stored still (`p1600`, then `p1024`, then `p512`, then the poster, then the thumbnail) and the longest stored clip (`clip480`, then `clip480-5s`): grid links, lightbox, Live Photos, `icedepot preview`, share links.
- The route, catalog sync, rebuild and archive delete accept all five preview variants.
- The cost estimate counts each choice at its own size (counted high): 512 px up to 100 KB, 1024 px up to 250 KB, a 5-second clip up to 1.5 MB, a 10-second clip up to 3 MB. The estimate line names the sizes chosen.
- PDFs: the first page becomes a grid thumbnail `s256` and, with photo previews on, a `p512` or `p1024` preview, like a photo. The page is drawn by IceDepot's own Python in a separate, isolated process (`python -I -m icedepot.core.pdf_page`) with the usual time limit, so a damaged or hostile PDF can at worst end that process, never the archive. The estimate counts a PDF's thumbnail and preview like a photo's.
- Icons: a file with no thumbnail shows an SVG icon of its type (photo, video, PDF, document, spreadsheet, presentation, text, audio, compressed archive) or the "unknown" icon, instead of a plain tile with its name. The icons are IceDepot's own SVG files under `web/static/icons/`.

Mixing older and newer versions: an IceDepot older than this change keeps only `s256`, `p1600`, `poster` and `clip480` records when it syncs a catalog (it drops the new variants with a warning). The objects stay in the bucket, and a rebuild with this version records them again: it now adds every standard variant found that is not recorded yet, not only for objects with no thumbnail at all. This is the existing safety check against planted keys, not a new problem.

## Capabilities

### Modified Capabilities

- `thumbnails`: photo preview sizes, clip lengths, the choices per archive, variant file types.
- `archive-browsing`: largest stored still and longest stored clip, with any mix.
- `preview-viewing`: the route's variants.
- `catalog`: the variants kept when records are replaced.
- `catalog-snapshots`: the variants a rebuild records, also beside ones already recorded; a recovered PDF keeps its media record.
- `archive-delete`: the variants deleted with a file.
- `cost-estimate`: preview sizes per choice; PDF thumbnails and previews.
- `command-line`: `--preview-size` and `--clip-length`; the estimate names the sizes.
- `archive-page`: size and length choices on the form.
- `archive-upload`: manifest lines of PDFs carry their media and thumbnails.

### New behaviour inside existing capabilities

- `thumbnails`: PDF first-page thumbnails, drawn in a separate process; archives with mixed previews.
- `archive-browsing`: file type icons.

## Impact

- `core/media.py`, `core/storage.py`, `core/cost.py`, `core/browse.py`, `core/previews.py`, new `core/pdf_page.py` and `core/file_icons.py`, `cli/main.py`, `web/archive.py`, the grid and archive templates, new `web/static/icons/*.svg`; their tests.
- `docs/SPEC.md` (4.2, 7, the `thumbs` table, the previews cost example, decision 25), README, NOTICE, CHANGELOG.
- **New dependency: pypdfium2** (Apache-2.0 or BSD-3-Clause; its wheels carry a PDFium build whose bundled libraries are under permissive licenses, FreeType under the FreeType License). Why: Pillow can write PDFs but cannot draw them, and the alternatives are worse: PyMuPDF is AGPL, poppler needs a separate install on Windows, and Quick Look exists on macOS only. PDFium is the PDF engine of Chrome, has no network code, and pypdfium2 ships wheels for macOS, Windows and Linux.
- No change to the setup template. Safety rules unchanged: previews are still written only under `_thumbs/`, never overwriting; the PDF is only read; no network call.
