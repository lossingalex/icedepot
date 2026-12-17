## Context

The catalog (SQLite, `core/catalog.py`) holds objects, aliases, media and thumbnails per bucket (version 4). M2 adds browse pages (folder view, gallery, timeline) that all need a fast way to list files by words and filters. SPEC 8 names a `search` FTS5 table over file name, path, tags, notes, place and caption.

## Goals / Non-Goals

**Goals:** find any file in under a second on a large catalog; one core function used by the CLI and the web; the index never out of step with the records, whichever code writes them; older catalogs keep working.

**Non-Goals:** restore status (M3), tags, notes, captions and saved searches (backlog), AI search (after 1.0), the browse pages themselves (other M2 changes).

## Decisions

1. **FTS5 table `search`, one row per object, row id = object id.** Columns: `paths` (own collection/relative path and every alias path), `taken` (capture date `YYYY-MM-DD`), `kind`, `place`, `camera` (camera and lens). Tokenizer `unicode61 remove_diacritics 2` (accents ignored, `_`, `-`, `.` and `/` split words) with prefix indexes of 2 and 3 characters so prefix queries stay fast. The table stores its own copy of the text: simpler and safer than an external-content table, at the cost of the paths being stored twice.
2. **Triggers keep it in step.** After an insert, delete or path change on `objects`, and after any write to `aliases` or `media`, a trigger deletes the object's row and inserts it again from the tables. This covers the archive, the rebuild, `load_from` and any future writer, with no Python code to remember. A later version that rebuilds `objects` (as version 4 did) must create the object triggers again.
3. **Migration scripts may hold triggers.** Migration scripts were split on every `;`, which breaks a trigger body. They are now split into complete statements with `sqlite3.complete_statement`.
4. **Queries.** Each typed word becomes a quoted FTS phrase with a prefix star, so no FTS syntax typed by the user can break the query, and all words must match. Filters are plain SQL on `objects` joined with `media`. The date of a file is its capture date, or its modified date (local time) when it has no media record. The type of a file with no media record comes from its extension, through a function registered on the connection (`kind_of`, the same rule as thumbnails); it is never used by a trigger, so the file stays usable by other SQLite tools.
5. **Scope.** Search is within one bucket, like every catalog lookup since version 4. The CLI and the endpoint use the last bucket archived to on this computer unless told otherwise, as `icedepot report` does, so they work without signing in.
6. **Results.** At most 1,000 per call (default 100), with an offset for paging and the total count, so a page can say "2,431 files" and load more.

## Risks / Trade-offs

- A Python built against an SQLite without FTS5 cannot upgrade the catalog. Python's own builds for Linux, macOS and Windows, and those uv installs, all include FTS5; CI checks it on all three.
- A read-only open of an older catalog builds the index in memory each time, until the catalog is next opened for writing (any archive run upgrades the file).
- Prefix search finds words by their start, not by any part (`1234` does not find `IMG1234`): a trigram index would, at about three times the size. Kept simple for now.
