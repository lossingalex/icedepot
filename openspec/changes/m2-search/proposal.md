## Why

M2 (docs/SPEC.md section 14) needs people to find any archived file in under a second, without restoring anything. Section 4.3 asks for full-text search on names and paths (SQLite FTS5) and filters by date range, type, size, camera, collection and status. Today the catalog can only look up a file by its exact path, key or content. This change adds search to the core, the command line and a JSON endpoint that the browse pages of M2 will use.

## What Changes

- **Catalog version 5.** A full-text index (SQLite FTS5) of every object: its path (collection and relative path) and the other paths where its content was found (aliases), its capture date, its type, its place and its camera and lens. SQLite triggers keep the index in step with every write to objects, aliases and media, so every code path that writes the catalog (archive, rebuild, snapshot restore) keeps it right. Upgrading a version 4 catalog builds the index from the existing records in the same transaction.
- **Search in the core.** One function takes the words typed and the filters, and returns the matching files of one bucket, newest first by default, with the total count. Words match the start of words in names and paths, in any order, accents ignored ("sam" finds `Samui`, "ete" finds `Été`). Filters: type (photo, video, other), date range (capture date, or the file's modified date when there is none), size range, camera, collection and status (verified by default). Sort orders: newest, oldest, path, largest, smallest, best match.
- **`icedepot search` command.** Prints the files found, or JSON with `--json`. It reads the local catalog only: no AWS call, no sign-in. It searches the last bucket archived to on this computer, or the one given with `--bucket`, and names it.
- **`GET /api/search`** on the local web server returns the same results as JSON, for the browse pages to come. It only reads the catalog and is covered by the server's launch-token protection like every other route.
- **Speed.** A test builds a catalog of 100,000 files on disk and checks that opening it and running typical searches each take under one second.

Restore status as a filter (SPEC 4.3) needs the restore tables of M3; until then, the status filter covers `verified`, `uploading` and `missing`. Tags, notes and captions in the index come with the tags backlog item: they need new columns, added then by a later catalog version.

## Capabilities

### New Capabilities

- `catalog-search`: full-text search and filters over the catalog, the `icedepot search` command and the search endpoint.

### Modified Capabilities

- `catalog`: catalog version 5 adds the search index and keeps it in step with the records.

## Impact

- Code: `core/catalog.py` (version 5, migration scripts with triggers), new `core/search.py`, `cli/main.py`, `web/app.py` (new route).
- No new dependency: FTS5 is part of the SQLite that ships with Python on Linux, macOS and Windows (a test checks it).
- No AWS call added, no IAM change. The five safety rules hold: search only reads the catalog, never a local file, and writes nothing to the bucket.
- The catalog file grows by about the size of the paths it holds.
