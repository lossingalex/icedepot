# Tasks

## 1. Core

- [x] 1.1 Variants `p512`, `p1024`, `clip480-5s` beside `p1600` and `clip480`; storage extensions, content types and the stored-variant list
- [x] 1.2 `Previews` gains `photo_size` and `clip_seconds` (checked); `prepare` makes the chosen size and length
- [x] 1.3 Largest stored still and longest stored clip in browse items and `previews.best_variant`
- [x] 1.4 Cost estimate per choice, with a line naming the sizes

## 2. Command line and web

- [x] 2.1 `icedepot archive --preview-size 512|1024 --clip-length 5|10`; estimate text
- [x] 2.2 Archive form: size and length choices, smaller one selected; estimate text

## 3. PDFs and icons

- [x] 3.1 `core/pdf_page.py` draws the first page in a separate isolated process; `media.prepare` makes `s256` and the chosen preview of PDFs, with reasons on failure
- [x] 3.2 Estimate counts PDF thumbnails and previews and names them
- [x] 3.3 `core/file_icons.py` and ten SVG icons; grid tiles show them for files with no thumbnail
- [x] 3.4 Archive form and `--previews` help name PDFs

## 4. Tests and docs

- [x] 4.1 Tests: sizes and lengths made, choices, estimate, CLI and form, and an archive with a mix of `p1600`, `p1024`, `p512`, `clip480` and `clip480-5s` in the grid, lightbox, Live Photos, route, share, sync, rebuild and delete
- [x] 4.2 `docs/SPEC.md` (4.2, 7, `thumbs` table, previews example, decision 25), README, NOTICE, CHANGELOG
- [x] 4.3 `uv run poe check` and `openspec validate --all --strict` pass
