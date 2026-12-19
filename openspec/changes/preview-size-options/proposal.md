# Proposal

## Why

Photo previews (1600 px) and video clips (10 seconds) are larger than most people need to recognise a photo or a video in the archive, and every byte stays in S3 Standard for as long as the archive lives. The maintainer decided (2026-12-19) to make them smaller by default and let the user pick the larger size per archive:

- Photos: a 512 px preview by default, 1024 px as the other choice.
- Videos: a 5-second 480p clip by default, a 10-second 480p clip as the other choice.

Archives already hold 1600 px previews and 10-second clips, and later runs may use either choice, so one archive will hold a mix. Everything that shows or handles previews must work with any mix.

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

Mixing older and newer versions: an IceDepot older than this change keeps only `s256`, `p1600`, `poster` and `clip480` records when it syncs a catalog (it drops the new variants with a warning). The objects stay in the bucket, and this version records them again on its next rebuild. This is the existing safety check against planted keys, not a new problem.

## Capabilities

### Modified Capabilities

- `thumbnails`: photo preview sizes, clip lengths, the choices per archive, variant file types.
- `archive-browsing`: largest stored still and longest stored clip, with any mix.
- `preview-viewing`: the route's variants.
- `catalog`: the variants kept when records are replaced.
- `catalog-snapshots`: the variants a rebuild records.
- `archive-delete`: the variants deleted with a file.
- `cost-estimate`: preview sizes per choice.
- `command-line`: `--preview-size` and `--clip-length`.
- `archive-page`: size and length choices on the form.

## Impact

- `core/media.py`, `core/storage.py`, `core/cost.py`, `core/browse.py`, `core/previews.py`, `cli/main.py`, `web/archive.py`, archive templates; their tests.
- `docs/SPEC.md` (4.2, 7, the `thumbs` table, the previews cost example), README, CHANGELOG.
- No new dependency. No change to the setup template. Safety rules unchanged: previews are still written only under `_thumbs/`, never overwriting.
