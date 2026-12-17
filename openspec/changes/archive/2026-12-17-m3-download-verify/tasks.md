# Tasks

## 1. Core

- [x] 1.1 `restores.sqlite` migration 2: `downloads` and `fetched` tables; store methods
- [x] 1.2 `core/download.py`: safe target paths, free names, exclusive create, SHA-256 while downloading, resume with `Range`, disk space check, results recorded
- [x] 1.3 Free allowance: `cost.free_download_bytes`, month count, free-download mode for downloads
- [x] 1.4 Free-download mode for requests: split the basket, the rest to a new open basket

## 2. Command line and web

- [x] 2.1 `icedepot restore download`, `request --free-only`, allowance in `show`, estimates with the allowance left
- [x] 2.2 Basket page: download form, background download with progress, download states; free-download box on the request form
- [x] 2.3 README, CHANGELOG, docs/SPEC.md decision log

## 3. Checks

- [x] 3.1 `uv run poe check` and `openspec validate --all --strict`
