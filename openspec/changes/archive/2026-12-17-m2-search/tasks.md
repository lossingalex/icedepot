# Tasks

## 1. Catalog

- [x] 1.1 Catalog version 5: FTS5 `search` table, triggers on objects, aliases and media, index built from existing records on upgrade
- [x] 1.2 Migration scripts split into complete statements, so triggers work

## 2. Search

- [x] 2.1 `core/search.py`: query, filters, sort orders, paging, total count, safe FTS query from typed words
- [x] 2.2 Size and date parsing for the command line and the endpoint
- [x] 2.3 Speed test: 100,000 files on disk, open and search under one second

## 3. Command and endpoint

- [x] 3.1 `icedepot search` with filters, `--bucket` and `--json`
- [x] 3.2 `GET /api/search` on the local web server

## 4. Checks

- [x] 4.1 `uv run poe check` and `openspec validate --all --strict`
