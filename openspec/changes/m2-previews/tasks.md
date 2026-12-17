# Tasks

## 1. Core

- [x] 1.1 `media`: `Previews` choices, `p1600` photo previews (Pillow and Quick Look), `clip480` clips (ffmpeg with encoder fallback, `avconvert` on macOS), clip checks, private temporary folder
- [x] 1.2 `storage`: keys and content types per variant (`.mp4` for clips)
- [x] 1.3 `archive`: store previews after verification, results and summary counts kept apart from thumbnails
- [x] 1.4 `cost`: previews in the estimate, following the choices
- [x] 1.5 `catalog`: find a variant of a SHA-256 with its bucket (no schema change)
- [x] 1.6 `previews`: local cache and fetch from the bucket

## 2. Command line and web

- [x] 2.1 `archive --previews/--no-previews --clips/--no-clips`; estimate and summary lines
- [x] 2.2 `icedepot preview KEY [--output FILE]`
- [x] 2.3 Archive form boxes passed to the job
- [x] 2.4 `/previews/<sha>/<variant>` route with byte ranges

## 3. Tests and docs

- [x] 3.1 Tests for every scenario (moto and generated media only; macOS tools faked)
- [x] 3.2 README Limitations: clips need macOS or a user-installed ffmpeg
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict`
