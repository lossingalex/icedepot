# Tasks

## 1. Core

- [x] 1.1 `core/photos_import.py`: `PhotoItem.has_raw` and `burst`; `split_bursts`; `Summary.raw`; `_missing_part` needs the RAW file of a pair. Tests: pair with and without its RAW written, a pair that is also a Live Photo, bursts split out, summary counts

## 2. Adapter and command

- [x] 2.1 `integrations/apple_photos.py`: `raw_photo=True` for the original, `has_raw` and `burst` from osxphotos; adapter tests with the fake (options passed, flags read, hidden frames)
- [x] 2.2 `cli/photos.py`: leave bursts out with a message, RAW count in the summary; tests for the dry run and an import with a burst and a pair whose RAW is not written
- [x] 2.3 Review round 1: item size counts the RAW file (on disk, or 6 times the JPEG when in iCloud); `album_decision` leaves out bursts; burst pick type 0 counts as shown. Tests

## 3. Docs and checks

- [x] 3.1 README (Photos import), CHANGELOG; `uv run poe check` and `openspec validate --all --strict` pass

## Workflow follow-up

- Review, archive the change, squash merge on green CI.
