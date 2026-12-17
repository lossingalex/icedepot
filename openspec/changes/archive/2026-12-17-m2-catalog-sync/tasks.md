# Tasks

## 1. Core

- [x] 1.1 `snapshot.Saved.sha256` and `snapshot.newest`
- [x] 1.2 `rebuild.rebuild(base=...)`: start from a given catalog
- [x] 1.3 `core/sync.py`: sync record file, bucket state, the four cases, lock rules, copy of the old catalog on merge
- [x] 1.4 Record after a snapshot this computer saved (archive page, CLI archive, `icedepot snapshot`)

## 2. Command line and page

- [x] 2.1 `icedepot sync`
- [x] 2.2 `icedepot archive` syncs before planning
- [x] 2.3 Home page: one background sync per server run, status line, "Sync now"

## 3. Checks

- [x] 3.1 Two-computer tests with moto (two data folders, one bucket)
- [x] 3.2 `uv run poe check` and `openspec validate --all --strict`
