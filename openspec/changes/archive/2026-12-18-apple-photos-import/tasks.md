# Tasks

## 1. Core

- [x] 1.1 `core/live_photos.py`: find the video of a Live Photo still and the still of a video, by folder, name and duration
- [x] 1.2 `core/browse.py`: fold Live Photo videos into their still; `core/restore.py`: add both parts to the basket
- [x] 1.3 `core/photos_import.py`: selection, chunk, staging names, export of a chunk, album decision, with the library behind an interface

## 2. Integration and command line

- [x] 2.1 `integrations/apple_photos.py`: osxphotos adapter, imported lazily; `apple-photos` extra
- [x] 2.2 `icedepot photos albums` and `icedepot photos import`, refused off macOS and without the extra
- [x] 2.3 Grid "Live" mark and lightbox playing the video from the still

## 3. Tests and docs

- [x] 3.1 Tests with a fake library, moto and temporary folders
- [x] 3.2 README and CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
