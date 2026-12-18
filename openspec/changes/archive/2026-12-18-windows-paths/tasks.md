# Tasks

## 1. Core

- [x] 1.1 `core/local_paths.py`: long path prefix, plain form, files in use, Windows names
- [x] 1.2 Scan, hash, safe-to-delete, chunked mode and upload read through the long path form; a file in use is tried again, then reported in plain words
- [x] 1.3 Downloads: Windows names on Windows, long path form, renamed files listed

## 2. Command line and page

- [x] 2.1 `icedepot restore download` lists files that got a new name
- [x] 2.2 The basket page lists them too

## 3. Tests and docs

- [x] 3.1 Name and prefix rules tested for Windows on every system; real long paths on the Windows runner
- [x] 3.2 README and CHANGELOG
- [x] 3.3 `uv run poe check` and `openspec validate --all --strict` pass
