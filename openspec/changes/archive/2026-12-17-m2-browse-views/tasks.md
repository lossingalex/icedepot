# Tasks

## 1. Core

- [x] 1.1 `catalog`: a generic read query method (no schema change)
- [x] 1.2 `browse`: collections, folder listing, timeline months, month files, grid items with their stored variants

## 2. Command line and web

- [x] 2.1 `icedepot folders [COLLECTION [PATH]]` and `icedepot timeline [YYYY-MM]`
- [x] 2.2 `/browse` and `/timeline` pages with a thumbnail grid and pages of 200
- [x] 2.3 `static/lightbox.js` and styles; links from the home page

## 3. Tests and docs

- [x] 3.1 Tests for every scenario (temporary catalog only, no AWS)
- [x] 3.2 README and CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict`
