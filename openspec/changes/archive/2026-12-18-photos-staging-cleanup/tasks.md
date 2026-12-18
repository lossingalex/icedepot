# Tasks

## 1. Core

- [x] 1.1 `core/photos_import.py`: `remove_staged_copies` removes the verified copies of this run from the chunk folder, then empty folders; skips links and paths outside; refuses a folder inside a Photos library

## 2. Command line

- [x] 2.1 `icedepot photos import` runs the cleanup after the album step and says what it removed and kept; `--keep-staging` keeps everything

## 3. Safety and docs

- [x] 3.1 No-delete test: name `core/photos_import.py` (one `unlink`, one `rmdir`) as the only new exception
- [x] 3.2 Safety rule 2 in `CLAUDE.md` and `docs/SPEC.md`, README, CHANGELOG

## 4. Tests

- [x] 4.1 Cleanup: verified only, Live Photo pairs, files it did not export, links, paths outside, Photos library folder, failures
- [x] 4.2 Command: default cleanup, `--keep-staging`, declined upload, other chunk folders untouched, Photos items unchanged
