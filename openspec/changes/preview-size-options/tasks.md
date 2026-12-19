# Tasks

## 1. Core

- [x] 1.1 Variants `p512`, `p1024`, `clip480-5s` beside `p1600` and `clip480`; storage extensions, content types and the stored-variant list
- [x] 1.2 `Previews` gains `photo_size` and `clip_seconds` (checked); `prepare` makes the chosen size and length
- [x] 1.3 Largest stored still and longest stored clip in browse items and `previews.best_variant`
- [x] 1.4 Cost estimate per choice, with a line naming the sizes

## 2. Command line and web

- [x] 2.1 `icedepot archive --preview-size 512|1024 --clip-length 5|10`; estimate text
- [x] 2.2 Archive form: size and length choices, smaller one selected; estimate text

## 3. Tests and docs

- [x] 3.1 Tests: sizes and lengths made, choices, estimate, CLI and form, and an archive with a mix of `p1600`, `p1024`, `p512`, `clip480` and `clip480-5s` in the grid, lightbox, Live Photos, route, share, sync, rebuild and delete
- [x] 3.2 `docs/SPEC.md` (4.2, 7, `thumbs` table, previews example), README, CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
