# Tasks

## 1. CI

- [x] 1.1 Run Linux and Windows with Python 3.11 to 3.13 on every pull request, push to `main` and manual run (`ci.yml`)
- [x] 1.2 Run macOS with Python 3.11 to 3.13 on pull requests too (`macos.yml`)

## 2. Windows fixes

- [x] 2.1 Convert file dates to local time from UTC in `core/media.py`
- [x] 2.2 Keep the real platform on Windows in the ffmpeg PATH test

## 3. Docs

- [x] 3.1 Update `docs/SPEC.md` section 13 and `docs/going-public.md`
- [x] 3.2 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass
