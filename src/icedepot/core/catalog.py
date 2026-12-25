# SPDX-License-Identifier: Apache-2.0
"""The local catalog: one SQLite file in the app data folder (SPEC section 8).

It records archived objects, the other paths where their content was found (aliases) and
archive batches, and the media metadata and thumbnails of photos and videos. Every object
belongs to one bucket: lookups take the bucket, and an object counts as archived only there.
The schema version is kept in ``PRAGMA user_version``; each entry of ``MIGRATIONS`` takes the
file one version up. Version 5 adds the full-text search index used by ``core.search``, version
6 the place where a moved file is shown (``core.moves``), version 7 the folders the user made.
Tables for jobs and restores are added
by the pieces that use them, as new migrations.
"""

from __future__ import annotations

import functools
import json
import re
import sqlite3
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from icedepot.core import config, places, storage

if TYPE_CHECKING:
    from icedepot.core.media import Media

CATALOG_FILE = "catalog.sqlite"

STATUS_UPLOADING = "uploading"
STATUS_VERIFIED = "verified"
STATUS_MISSING = "missing"
STATUSES = (STATUS_UPLOADING, STATUS_VERIFIED, STATUS_MISSING)

# The text indexed for an object ``o`` with its media record ``m`` (version 5): its own path and
# its alias paths, the day of its capture date, its type, place, camera and lens.
_SEARCH_ROW = """
    o.id,
    o.collection || '/' || o.rel_path || coalesce(' ' || (
        SELECT group_concat(a.collection || '/' || a.rel_path, ' ')
        FROM aliases a WHERE a.object_id = o.id), ''),
    substr(m.captured_at, 1, 10),
    m.kind,
    m.place,
    trim(coalesce(m.camera, '') || ' ' || coalesce(m.lens, ''))
"""
# Since version 6 also the place a moved file is shown at.
_SEARCH_ROW_6 = _SEARCH_ROW.replace(
    "o.rel_path ||",
    "o.rel_path || coalesce(' ' || o.shown_collection || '/' || o.shown_path, '') ||",
    1,
)


def _index_trigger(name: str, event: str, *object_ids: str, row: str = _SEARCH_ROW) -> str:
    """A trigger that indexes the objects ``object_ids`` again after ``event``."""
    body = "".join(
        f"DELETE FROM search WHERE rowid = {object_id}; "  # noqa: S608 - fixed SQL, no input
        f"INSERT INTO search (rowid, paths, taken, kind, place, camera) "
        f"SELECT {row} FROM objects o LEFT JOIN media m ON m.object_id = o.id "
        f"WHERE o.id = {object_id}; "
        for object_id in object_ids
    )
    return f"CREATE TRIGGER {name} {event} BEGIN {body}END;"


# The triggers that index an object again, with the row of version 6.
_INDEX_TRIGGERS_6: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("objects_search_insert", "AFTER INSERT ON objects", ("NEW.id",)),
    (
        "objects_search_paths",
        "AFTER UPDATE OF collection, rel_path, shown_collection, shown_path ON objects",
        ("NEW.id",),
    ),
    ("aliases_search_insert", "AFTER INSERT ON aliases", ("NEW.object_id",)),
    ("aliases_search_update", "AFTER UPDATE ON aliases", ("NEW.object_id", "OLD.object_id")),
    ("aliases_search_delete", "AFTER DELETE ON aliases", ("OLD.object_id",)),
    ("media_search_insert", "AFTER INSERT ON media", ("NEW.object_id",)),
    ("media_search_update", "AFTER UPDATE ON media", ("NEW.object_id", "OLD.object_id")),
    ("media_search_delete", "AFTER DELETE ON media", ("OLD.object_id",)),
)


MIGRATIONS: tuple[str, ...] = (
    # Version 1: objects, aliases, batches.
    """
    CREATE TABLE batches (
        id TEXT PRIMARY KEY,
        source TEXT NOT NULL,
        collection TEXT NOT NULL,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        files INTEGER NOT NULL DEFAULT 0,
        bytes INTEGER NOT NULL DEFAULT 0,
        report TEXT
    );
    CREATE TABLE objects (
        id INTEGER PRIMARY KEY,
        key TEXT NOT NULL UNIQUE,
        collection TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        size INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        mtime_ns INTEGER NOT NULL,
        storage_class TEXT,
        s3_checksum TEXT,
        version_id TEXT,
        mime TEXT,
        batch_id TEXT REFERENCES batches(id),
        source_path TEXT,
        uploaded_at TEXT,
        status TEXT NOT NULL CHECK (status IN ('uploading', 'verified', 'missing'))
    );
    CREATE INDEX objects_sha256 ON objects(sha256);
    CREATE INDEX objects_path ON objects(collection, rel_path);
    CREATE TABLE aliases (
        id INTEGER PRIMARY KEY,
        object_id INTEGER NOT NULL REFERENCES objects(id),
        collection TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        batch_id TEXT REFERENCES batches(id),
        UNIQUE (object_id, collection, rel_path)
    );
    CREATE INDEX aliases_path ON aliases(collection, rel_path);
    """,
    # Version 2: the bucket of each batch (for the "where did my files go" note), the
    # modified time of the file found at each alias path, and the modified time last seen
    # at an object's own path when an archive run confirmed the file by its hash (both for
    # the safe-to-delete report). All stay empty on rows written by version 1.
    """
    ALTER TABLE batches ADD COLUMN bucket TEXT;
    ALTER TABLE aliases ADD COLUMN mtime_ns INTEGER;
    ALTER TABLE objects ADD COLUMN seen_mtime_ns INTEGER;
    """,
    # Version 3: media metadata and thumbnails of photos and videos (SPEC 8). captured_from
    # says where the capture date came from: exif, video or file (the modified time).
    """
    CREATE TABLE media (
        object_id INTEGER PRIMARY KEY REFERENCES objects(id),
        kind TEXT NOT NULL CHECK (kind IN ('photo', 'video', 'other')),
        captured_at TEXT,
        captured_from TEXT,
        width INTEGER,
        height INTEGER,
        duration_s REAL,
        camera TEXT,
        lens TEXT,
        lat REAL,
        lon REAL,
        place TEXT
    );
    CREATE INDEX media_captured ON media(captured_at);
    CREATE TABLE thumbs (
        object_id INTEGER NOT NULL REFERENCES objects(id),
        variant TEXT NOT NULL,
        key TEXT NOT NULL,
        bytes INTEGER NOT NULL,
        PRIMARY KEY (object_id, variant)
    );
    """,
    # Version 4: the bucket and region of each object, and keys unique per bucket, so a file
    # counts as archived only in the bucket it is in. SQLite cannot change a UNIQUE constraint,
    # so the table is rebuilt with the same ids (foreign keys are off during the upgrade and
    # checked before it commits). An object gets the bucket of its batch, recorded at the
    # start of every upload since version 2; an object whose batch has no bucket (version 1)
    # keeps none and counts as archived in no bucket. The region is the end of IceDepot's
    # bucket name, icedepot-<12-digit account>-<region>.
    """
    CREATE TABLE objects_v4 (
        id INTEGER PRIMARY KEY,
        bucket TEXT,
        region TEXT,
        key TEXT NOT NULL,
        collection TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        size INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        mtime_ns INTEGER NOT NULL,
        storage_class TEXT,
        s3_checksum TEXT,
        version_id TEXT,
        mime TEXT,
        batch_id TEXT REFERENCES batches(id),
        source_path TEXT,
        uploaded_at TEXT,
        status TEXT NOT NULL CHECK (status IN ('uploading', 'verified', 'missing')),
        seen_mtime_ns INTEGER,
        UNIQUE (bucket, key)
    );
    INSERT INTO objects_v4 (id, bucket, region, key, collection, rel_path, size, sha256,
        mtime_ns, storage_class, s3_checksum, version_id, mime, batch_id, source_path,
        uploaded_at, status, seen_mtime_ns)
    SELECT o.id, b.bucket,
        CASE WHEN b.bucket GLOB
            'icedepot-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-?*'
            THEN substr(b.bucket, 23) END,
        o.key, o.collection, o.rel_path, o.size, o.sha256, o.mtime_ns, o.storage_class,
        o.s3_checksum, o.version_id, o.mime, o.batch_id, o.source_path, o.uploaded_at, o.status,
        o.seen_mtime_ns
    FROM objects o LEFT JOIN batches b ON b.id = o.batch_id;
    DROP TABLE objects;
    ALTER TABLE objects_v4 RENAME TO objects;
    CREATE INDEX objects_sha256 ON objects(bucket, sha256);
    CREATE INDEX objects_path ON objects(collection, rel_path);
    """,
    # Version 5: the full-text search index (SQLite FTS5), one row per object with the object's
    # id as row id. Triggers keep it in step with every write to objects, aliases and media, so
    # no writer has to remember it. A later version that rebuilds ``objects`` (as version 4
    # did) drops the object triggers with the table and must create them again.
    f"""
    CREATE VIRTUAL TABLE search USING fts5(
        paths, taken, kind, place, camera,
        tokenize = 'unicode61 remove_diacritics 2', prefix = '2 3'
    );
    {_index_trigger("objects_search_insert", "AFTER INSERT ON objects", "NEW.id")}
    {
        _index_trigger(
            "objects_search_paths", "AFTER UPDATE OF collection, rel_path ON objects", "NEW.id"
        )
    }
    CREATE TRIGGER objects_search_delete AFTER DELETE ON objects BEGIN
        DELETE FROM search WHERE rowid = OLD.id;
    END;
    {_index_trigger("aliases_search_insert", "AFTER INSERT ON aliases", "NEW.object_id")}
    {
        _index_trigger(
            "aliases_search_update", "AFTER UPDATE ON aliases", "NEW.object_id", "OLD.object_id"
        )
    }
    {_index_trigger("aliases_search_delete", "AFTER DELETE ON aliases", "OLD.object_id")}
    {_index_trigger("media_search_insert", "AFTER INSERT ON media", "NEW.object_id")}
    {
        _index_trigger(
            "media_search_update", "AFTER UPDATE ON media", "NEW.object_id", "OLD.object_id"
        )
    }
    {_index_trigger("media_search_delete", "AFTER DELETE ON media", "OLD.object_id")}
    INSERT INTO search (rowid, paths, taken, kind, place, camera)
    SELECT {_SEARCH_ROW} FROM objects o LEFT JOIN media m ON m.object_id = o.id;
    """,  # noqa: S608 - fixed SQL, no input
    # Version 6: the place where a moved file is shown (specs/move-files). Both columns are
    # empty for a file that was never moved: it is shown at the path it was archived from.
    # ``place_collection`` and ``place_path`` are worked out from the others and never stored.
    # No file has a place yet, so the search index stays as it is; its triggers are made again
    # to follow the place. ``moves`` holds the names of the bucket's move records that this
    # catalog has followed (``applied`` is 0 while one is being written), so a sync sees when
    # one is missing: an older IceDepot saves a catalog without any.
    f"""
    CREATE TABLE moves (
        bucket TEXT NOT NULL,
        record TEXT NOT NULL,
        applied INTEGER NOT NULL,
        PRIMARY KEY (bucket, record)
    );
    ALTER TABLE objects ADD COLUMN shown_collection TEXT;
    ALTER TABLE objects ADD COLUMN shown_path TEXT;
    ALTER TABLE objects ADD COLUMN place_collection TEXT
        GENERATED ALWAYS AS (coalesce(shown_collection, collection)) VIRTUAL;
    ALTER TABLE objects ADD COLUMN place_path TEXT
        GENERATED ALWAYS AS (coalesce(shown_path, rel_path)) VIRTUAL;
    CREATE INDEX objects_place ON objects(bucket, place_collection, place_path);
    {
        "".join(
            f"DROP TRIGGER {name}; {_index_trigger(name, event, *ids, row=_SEARCH_ROW_6)}"
            for name, event, ids in _INDEX_TRIGGERS_6
        )
    }
    """,
    # Version 7: the folders the user made (specs/move-files). They are shown with no file in
    # them too; every other folder is there because of the files shown in it. An empty path is
    # a folder at the top.
    """
    CREATE TABLE folders (
        bucket TEXT NOT NULL,
        collection TEXT NOT NULL,
        path TEXT NOT NULL,
        PRIMARY KEY (bucket, collection, path)
    );
    """,
)
SCHEMA_VERSION = len(MIGRATIONS)


# Marks the file as an IceDepot catalog ("ICED"), so another program's database is refused.
APPLICATION_ID = 0x49434544
BUSY_TIMEOUT_S = 5.0

# SQLite result codes (https://sqlite.org/rescode.html).
SQLITE_BUSY = 5
SQLITE_LOCKED = 6
SQLITE_NOTADB = 26
SQLITE_READONLY_ROLLBACK = 776


# The rows of one bucket, per table, parents first and in a fixed order (``bucket_copy``).
# ``{columns}`` is filled with the table's own column names.
_BUCKET_TABLES: tuple[tuple[str, str], ...] = (
    (
        "batches",
        "SELECT {columns} FROM batches t WHERE t.bucket = ? "
        "OR t.id IN (SELECT batch_id FROM objects WHERE bucket = ?) "
        "OR t.id IN (SELECT a.batch_id FROM aliases a JOIN objects o ON o.id = a.object_id "
        "WHERE o.bucket = ?) ORDER BY t.id",
    ),
    ("objects", "SELECT {columns} FROM objects t WHERE t.bucket = ? ORDER BY t.id"),
    (
        "aliases",
        "SELECT {columns} FROM aliases t "
        "WHERE t.object_id IN (SELECT id FROM objects WHERE bucket = ?) ORDER BY t.id",
    ),
    (
        "media",
        "SELECT {columns} FROM media t "
        "WHERE t.object_id IN (SELECT id FROM objects WHERE bucket = ?) ORDER BY t.object_id",
    ),
    (
        "thumbs",
        "SELECT {columns} FROM thumbs t "
        "WHERE t.object_id IN (SELECT id FROM objects WHERE bucket = ?) "
        "ORDER BY t.object_id, t.variant",
    ),
    ("moves", "SELECT {columns} FROM moves t WHERE t.bucket = ? ORDER BY t.record"),
    (
        "folders",
        "SELECT {columns} FROM folders t WHERE t.bucket = ? ORDER BY t.collection, t.path",
    ),
)
# Removes the records of one bucket, children first; a batch stays while a kept record uses it.
_DROP_BUCKET: tuple[str, ...] = (
    "DELETE FROM thumbs WHERE object_id IN (SELECT id FROM objects WHERE bucket = ?)",
    "DELETE FROM media WHERE object_id IN (SELECT id FROM objects WHERE bucket = ?)",
    "DELETE FROM aliases WHERE object_id IN (SELECT id FROM objects WHERE bucket = ?)",
    "DELETE FROM objects WHERE bucket = ?",
    "DELETE FROM moves WHERE bucket = ?",
    "DELETE FROM folders WHERE bucket = ?",
    "DELETE FROM batches WHERE bucket = ? "
    "AND id NOT IN (SELECT batch_id FROM objects WHERE batch_id IS NOT NULL) "
    "AND id NOT IN (SELECT batch_id FROM aliases WHERE batch_id IS NOT NULL)",
)


def _drop_unexpected_thumbs(
    incoming: dict[str, tuple[list[str], list[tuple[Any, ...]]]],
) -> list[str]:
    """Leave out of ``incoming`` the thumbnail rows with a non-standard key; describe them."""
    columns, rows = incoming["objects"]
    at_id, at_key, at_sha = (columns.index(name) for name in ("id", "key", "sha256"))
    objects = {int(row[at_id]): (str(row[at_key]), str(row[at_sha])) for row in rows}
    columns, rows = incoming["thumbs"]
    at_object, at_variant, at_thumb = (
        columns.index(name) for name in ("object_id", "variant", "key")
    )
    kept: list[tuple[Any, ...]] = []
    dropped: list[str] = []
    for row in rows:
        key, sha256 = objects.get(int(row[at_object]), ("", ""))
        variant, thumb = str(row[at_variant]), str(row[at_thumb])
        if storage.is_thumbnail_key(sha256, variant, thumb):
            kept.append(row)
        else:
            dropped.append(f"{key}: {variant} {thumb}")
    incoming["thumbs"] = (columns, kept)
    return dropped


def _drop_unusable_places(
    incoming: dict[str, tuple[list[str], list[tuple[Any, ...]]]],
) -> None:
    """Show the objects of ``incoming`` whose place cannot be used where they were archived,
    and leave out the folders that cannot be shown."""
    columns, rows = incoming["folders"]
    at_collection, at_path = (columns.index(name) for name in ("collection", "path"))
    incoming["folders"] = (
        columns,
        [row for row in rows if places.is_folder(row[at_collection], row[at_path])],
    )
    columns, rows = incoming["objects"]
    at_collection, at_path = (columns.index(name) for name in ("shown_collection", "shown_path"))
    kept = []
    for row in rows:
        collection, path = row[at_collection], row[at_path]
        if (collection, path) != (None, None) and not places.is_place(collection, path):
            values = list(row)
            values[at_collection] = values[at_path] = None
            row = tuple(values)
        kept.append(row)
    incoming["objects"] = (columns, kept)


@functools.cache
def _own_columns() -> dict[str, tuple[str, ...]]:
    """The column names of each table of ``_BUCKET_TABLES`` in this IceDepot's schema."""
    with closing(_connect(":memory:")) as empty:
        _migrate(empty, None)
        return {table: _columns(empty, table) for table, _sql in _BUCKET_TABLES}


def _columns(connection: sqlite3.Connection, table: str) -> tuple[str, ...]:
    """The column names of one of the catalog's own tables, as the database has them."""
    return tuple(str(row[1]) for row in connection.execute(f"PRAGMA table_info({table})"))


def _check_columns(connection: sqlite3.Connection, name: object) -> None:
    """Raises CatalogError when a table does not have exactly the schema's columns."""
    for table, expected in _own_columns().items():
        if set(_columns(connection, table)) != set(expected):
            raise CatalogError(
                f"{name} cannot be used: its table {table} does not have the columns of an "
                "IceDepot catalog."
            )


def _insert_sql(table: str, columns: list[str], verb: str = "INSERT") -> str:
    """An insert into one of the catalog's own tables, with its own column names."""
    marks = ", ".join("?" for _ in columns)
    return f"{verb} INTO {table} ({', '.join(columns)}) VALUES ({marks})"


_ICEDEPOT_BUCKET = re.compile(r"^icedepot-(\d{12})-(.+)$")


class CatalogError(Exception):
    """The catalog cannot be opened or used."""


class CatalogBusy(CatalogError):
    """Another connection is writing to the catalog."""


def bucket_region(bucket: str) -> str | None:
    """The region in IceDepot's bucket name, icedepot-<account>-<region>; None for another name."""
    match = _ICEDEPOT_BUCKET.match(bucket)
    return match.group(2) if match else None


def bucket_account(bucket: str | None) -> str | None:
    """The 12-digit account in IceDepot's bucket name; None for another name or no bucket."""
    match = _ICEDEPOT_BUCKET.match(bucket or "")
    return match.group(1) if match else None


@dataclass(frozen=True)
class ArchivedObject:
    id: int
    key: str
    collection: str
    rel_path: str
    size: int
    sha256: str
    mtime_ns: int
    status: str
    batch_id: str | None = None
    bucket: str | None = None
    # Where the file is shown when it was moved (specs/move-files), else None.
    shown_collection: str | None = None
    shown_path: str | None = None

    @property
    def place(self) -> tuple[str, str]:
        """The collection and path the file is shown at."""
        if self.shown_collection is None or self.shown_path is None:
            return self.collection, self.rel_path
        return self.shown_collection, self.shown_path

    @property
    def name(self) -> str:
        """The file's name where it is shown."""
        return self.place[1].rsplit("/", 1)[-1]


# In the report of a run that was cut off, as json.dumps writes it: whether the first page still
# reminds of it.
REMIND = '"remind": true'
REMINDED = '"remind": false'

# The report of an archive run that a rebuild knows only from the details of its files.
FROM_METADATA = json.dumps({"rebuilt_from": "object metadata"})

_OBJECT = (
    "id, key, collection, rel_path, size, sha256, mtime_ns, status, batch_id, bucket, "
    "shown_collection, shown_path FROM objects"
)


@dataclass(frozen=True)
class VerifiedObject:
    """A verified object with what its manifest line needs."""

    id: int
    key: str
    collection: str
    rel_path: str
    size: int
    sha256: str
    mtime_ns: int
    storage_class: str | None
    s3_checksum: str | None
    version_id: str | None


@dataclass(frozen=True)
class AliasRecord:
    """An alias of a verified object, with the object's key and SHA-256."""

    key: str
    collection: str
    rel_path: str
    mtime_ns: int | None
    sha256: str


@dataclass(frozen=True)
class MediaRecord:
    """A row of the ``media`` table."""

    object_id: int
    kind: str
    captured_at: str | None
    captured_from: str | None
    width: int | None
    height: int | None
    duration_s: float | None
    camera: str | None
    lens: str | None
    lat: float | None
    lon: float | None
    place: str | None


@dataclass(frozen=True)
class Thumb:
    """A row of the ``thumbs`` table."""

    object_id: int
    variant: str
    key: str
    bytes: int


@dataclass(frozen=True)
class Batch:
    id: str
    source: str
    collection: str
    started_at: str
    finished_at: str | None
    files: int
    bytes: int
    report: str | None
    bucket: str | None = None


@dataclass(frozen=True)
class PathRecord:
    """A verified object recorded at a path, as its own path or as an alias.

    ``mtime_ns`` is the modified time recorded for that path: the object's own for its own
    path, the alias's for an alias (None for aliases written by catalog version 1).
    ``seen_mtime_ns`` is the modified time last confirmed by hash at the object's own path
    (always None for an alias, whose ``mtime_ns`` is updated instead). ``alias_id`` is None
    for the object's own path. ``bucket`` is the object's bucket.
    """

    object_id: int
    key: str
    size: int
    sha256: str
    mtime_ns: int | None
    bucket: str | None
    alias_id: int | None = None
    seen_mtime_ns: int | None = None

    def recorded_times(self) -> set[int]:
        return {t for t in (self.mtime_ns, self.seen_mtime_ns) if t is not None}


def catalog_path(folder: Path | None = None) -> Path:
    return (folder or config.data_dir()) / CATALOG_FILE


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _escape_glob(text: str) -> str:
    """Make GLOB's special characters literal: ``[`` first, as the others add brackets."""
    return text.replace("[", "[[]").replace("*", "[*]").replace("?", "[?]")


class Catalog:
    """An open catalog. Use ``open_catalog`` or ``open_read_only``; close it when done."""

    def __init__(self, connection: sqlite3.Connection, path: Path | None, read_only: bool) -> None:
        self._db = connection
        self.path = path
        self.read_only = read_only

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Catalog:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # Reads

    def _rows(self, sql: str, params: Iterable[object]) -> list[tuple[Any, ...]]:
        try:
            return list(self._db.execute(sql, tuple(params)).fetchall())
        except sqlite3.Error as error:
            raise _explain(error, self.path) from None

    def query(self, sql: str, params: Iterable[object] = ()) -> list[tuple[Any, ...]]:
        """Rows of a read query, for modules that read the catalog in their own way (search)."""
        return self._rows(sql, params)

    def _objects(self, sql: str, params: Iterable[object]) -> list[ArchivedObject]:
        return [ArchivedObject(*row) for row in self._rows(sql, params)]

    # Lookups that decide what is archived take the bucket. ``bucket = ?`` never matches None,
    # so with no bucket known (or for an object whose bucket was not recorded) nothing is found.

    def object_by_key(self, key: str, bucket: str | None) -> ArchivedObject | None:
        found = self._objects(
            f"SELECT {_OBJECT} WHERE bucket = ? AND key = ?",
            (bucket, key),
        )
        return found[0] if found else None

    def verified_by_sha256(self, sha256: str, bucket: str | None) -> ArchivedObject | None:
        """The oldest verified object in ``bucket`` with this content, or None."""
        found = self._objects(
            f"SELECT {_OBJECT} WHERE bucket = ? AND sha256 = ? AND status = ? ORDER BY id LIMIT 1",
            (bucket, sha256, STATUS_VERIFIED),
        )
        return found[0] if found else None

    def objects_at_path(
        self, collection: str, rel_path: str, bucket: str | None
    ) -> list[ArchivedObject]:
        """Every object in ``bucket`` found at this path, as its own path or as an alias."""
        return self._objects(
            "SELECT o.id, o.key, o.collection, o.rel_path, o.size, o.sha256, o.mtime_ns, "
            "o.status, o.batch_id, o.bucket, o.shown_collection, o.shown_path FROM objects o "
            "WHERE o.bucket = ? AND o.collection = ? AND o.rel_path = ? "
            "UNION SELECT o.id, o.key, o.collection, o.rel_path, o.size, o.sha256, o.mtime_ns, "
            "o.status, o.batch_id, o.bucket, o.shown_collection, o.shown_path FROM objects o "
            "JOIN aliases a ON a.object_id = o.id "
            "WHERE o.bucket = ? AND a.collection = ? AND a.rel_path = ? ORDER BY 1",
            (bucket, collection, rel_path, bucket, collection, rel_path),
        )

    def keys_with_prefix(self, prefix: str, bucket: str | None) -> set[str]:
        """Keys in ``bucket`` starting with ``prefix``, case-sensitively.

        GLOB is case-sensitive and, with a fixed prefix, uses the (bucket, key) index.
        """
        rows = self._rows(
            "SELECT key FROM objects WHERE bucket = ? AND key GLOB ?",
            (bucket, _escape_glob(prefix) + "*"),
        )
        return {str(row[0]) for row in rows if str(row[0]).startswith(prefix)}

    def object_by_id(self, object_id: int) -> ArchivedObject | None:
        found = self._objects(f"SELECT {_OBJECT} WHERE id = ?", (object_id,))
        return found[0] if found else None

    def upload_time(self, object_id: int) -> str | None:
        """When the object was uploaded (ISO 8601): its own time, else its batch's start.

        None when neither is recorded (an object recovered with no batch)."""
        rows = self._rows(
            "SELECT coalesce(o.uploaded_at, b.started_at) FROM objects o "
            "LEFT JOIN batches b ON b.id = o.batch_id WHERE o.id = ?",
            (object_id,),
        )
        return str(rows[0][0]) if rows and rows[0][0] is not None else None

    def alias_paths(self, object_id: int) -> list[str]:
        """The other paths recorded for the object's content, as ``collection/rel_path``."""
        rows = self._rows(
            "SELECT collection, rel_path FROM aliases WHERE object_id = ? ORDER BY id",
            (object_id,),
        )
        return [f"{row[0]}/{row[1]}" for row in rows]

    def contents_kept(self, bucket: str, ids: Iterable[int]) -> set[str]:
        """The SHA-256 of every object of ``bucket`` other than ``ids`` (any status).

        Thumbnails are named by content, so they stay while such an object has it."""
        skip = set(ids)
        rows = self._rows("SELECT id, sha256 FROM objects WHERE bucket = ?", (bucket,))
        return {str(sha256) for number, sha256 in rows if number not in skip}

    def has_alias(self, object_id: int, collection: str, rel_path: str) -> bool:
        rows = self._rows(
            "SELECT 1 FROM aliases WHERE object_id = ? AND collection = ? AND rel_path = ?",
            (object_id, collection, rel_path),
        )
        return bool(rows)

    def aliases_of(self, object_id: int) -> list[tuple[str, str, str | None, int | None]]:
        """The other paths of an object: collection, path, archive run and modification time."""
        rows = self._rows(
            "SELECT collection, rel_path, batch_id, mtime_ns FROM aliases WHERE object_id = ? "
            "ORDER BY id",
            (object_id,),
        )
        return [(str(row[0]), str(row[1]), row[2], row[3]) for row in rows]

    def alias_batches(self, object_id: int, collection: str, rel_path: str) -> list[str | None]:
        """The archive runs that recorded this other path of the object (None: not recorded)."""
        rows = self._rows(
            "SELECT DISTINCT batch_id FROM aliases "
            "WHERE object_id = ? AND collection = ? AND rel_path = ?",
            (object_id, collection, rel_path),
        )
        return [row[0] for row in rows]

    def records_at_path(
        self, collection: str, rel_path: str, bucket: str | None
    ) -> list[PathRecord]:
        """Verified objects in ``bucket`` recorded at this path, with the time recorded there."""
        rows = self._rows(
            "SELECT o.id, o.key, o.size, o.sha256, o.mtime_ns, o.bucket, NULL, o.seen_mtime_ns "
            "FROM objects o WHERE o.bucket = ? AND o.collection = ? AND o.rel_path = ? "
            "AND o.status = ? "
            "UNION ALL SELECT o.id, o.key, o.size, o.sha256, a.mtime_ns, o.bucket, a.id, NULL "
            "FROM aliases a JOIN objects o ON o.id = a.object_id "
            "WHERE o.bucket = ? AND a.collection = ? AND a.rel_path = ? AND o.status = ? "
            "ORDER BY 1",
            (bucket, collection, rel_path, STATUS_VERIFIED) * 2,
        )
        return [PathRecord(*row) for row in rows]

    def other_buckets_at_path(
        self, collection: str, rel_path: str, bucket: str | None
    ) -> list[str | None]:
        """Buckets other than ``bucket`` holding a verified object recorded at this path.

        None stands for objects whose bucket was not recorded (catalog version 1 batches).
        """
        rows = self._rows(
            "SELECT o.bucket FROM objects o WHERE o.collection = ? AND o.rel_path = ? "
            "AND o.status = ? "
            "UNION SELECT o.bucket FROM aliases a JOIN objects o ON o.id = a.object_id "
            "WHERE a.collection = ? AND a.rel_path = ? AND o.status = ?",
            (collection, rel_path, STATUS_VERIFIED, collection, rel_path, STATUS_VERIFIED),
        )
        found = {None if row[0] is None else str(row[0]) for row in rows}
        found.discard(bucket)
        return sorted(found, key=lambda name: (name is None, name or ""))

    def last_bucket(self) -> str | None:
        """The bucket of the most recently started batch that recorded one, or None.

        Without such a batch, the bucket of the newest object that has one (an object found
        by a rebuild with no batch named in its metadata).
        """
        rows = self._rows(
            "SELECT bucket FROM batches WHERE bucket IS NOT NULL "
            "ORDER BY started_at DESC, rowid DESC LIMIT 1",
            (),
        ) or self._rows(
            "SELECT bucket FROM objects WHERE bucket IS NOT NULL ORDER BY id DESC LIMIT 1", ()
        )
        return str(rows[0][0]) if rows else None

    def has_objects(self, bucket: str | None) -> bool:
        """Whether any object, in any status, is recorded in ``bucket``."""
        return bool(self._rows("SELECT 1 FROM objects WHERE bucket = ? LIMIT 1", (bucket,)))

    def batch(self, batch_id: str) -> Batch | None:
        rows = self._rows(
            "SELECT id, source, collection, started_at, finished_at, files, bytes, report, "
            "bucket FROM batches WHERE id = ?",
            (batch_id,),
        )
        return Batch(*rows[0]) if rows else None

    def recent_batches(self, bucket: str | None, limit: int = 10) -> list[Batch]:
        """The latest finished batches of ``bucket``, newest first."""
        return [
            Batch(*row)
            for row in self._rows(
                "SELECT id, source, collection, started_at, finished_at, files, bytes, report, "
                "bucket FROM batches WHERE bucket = ? AND finished_at IS NOT NULL "
                "ORDER BY started_at DESC, id DESC LIMIT ?",
                (bucket, limit),
            )
        ]

    def object_count(self, bucket: str | None = None) -> int:
        """Objects in the catalog, or in ``bucket`` only when given."""
        if bucket is None:
            return int(self._rows("SELECT COUNT(*) FROM objects", ())[0][0])
        return int(self._rows("SELECT COUNT(*) FROM objects WHERE bucket = ?", (bucket,))[0][0])

    def moved_count(self, bucket: str) -> int:
        """How many files of ``bucket`` are shown in another place than their own path."""
        rows = self._rows(
            "SELECT count(*) FROM objects WHERE bucket = ? AND shown_path IS NOT NULL", (bucket,)
        )
        return int(rows[0][0])

    def move_records(self, bucket: str) -> dict[str, bool]:
        """The move records of ``bucket`` this catalog knows, and whether each was followed to
        its end."""
        rows = self._rows("SELECT record, applied FROM moves WHERE bucket = ?", (bucket,))
        return {str(row[0]): bool(row[1]) for row in rows}

    def folders(self, bucket: str | None) -> list[tuple[str, str]]:
        """The folders the user made in ``bucket``, each as (collection, path)."""
        rows = self._rows(
            "SELECT collection, path FROM folders WHERE bucket = ? ORDER BY collection, path",
            (bucket,),
        )
        return [(str(row[0]), str(row[1])) for row in rows]

    def holds_bucket(self, bucket: str) -> bool:
        """Whether any object or batch of ``bucket`` is recorded."""
        return bool(
            self._rows(
                "SELECT 1 FROM objects WHERE bucket = ? "
                "UNION ALL SELECT 1 FROM batches WHERE bucket = ? LIMIT 1",
                (bucket, bucket),
            )
        )

    def media_for(self, object_id: int) -> MediaRecord | None:
        rows = self._rows(
            "SELECT object_id, kind, captured_at, captured_from, width, height, duration_s, "
            "camera, lens, lat, lon, place FROM media WHERE object_id = ?",
            (object_id,),
        )
        return MediaRecord(*rows[0]) if rows else None

    def thumbs_for(self, object_id: int) -> list[Thumb]:
        rows = self._rows(
            "SELECT object_id, variant, key, bytes FROM thumbs WHERE object_id = ? "
            "ORDER BY variant",
            (object_id,),
        )
        return [Thumb(*row) for row in rows]

    def stored_thumb(self, sha256: str, variant: str) -> tuple[str | None, Thumb] | None:
        """A thumbnail or preview of a file's content, with the bucket of its object.

        Only verified objects count; the most recently added one when several hold it.
        """
        rows = self._rows(
            "SELECT o.bucket, t.object_id, t.variant, t.key, t.bytes FROM thumbs t "
            "JOIN objects o ON o.id = t.object_id "
            "WHERE o.sha256 = ? AND t.variant = ? AND o.status = 'verified' "
            "ORDER BY o.id DESC LIMIT 1",
            (sha256, variant),
        )
        if not rows:
            return None
        bucket, *thumb = rows[0]
        return bucket, Thumb(*thumb)

    def unfinished_batches(self, bucket: str) -> list[Batch]:
        """Batches of ``bucket`` that an archive run started and never finished.

        Such a run was ended without its last step, for example when the program was closed
        or crashed. Batches recorded by a catalog rebuild have no finish time either, but
        always have a report, so they are not listed.
        """
        rows = self._rows(
            "SELECT id, source, collection, started_at, finished_at, files, bytes, report, "
            "bucket FROM batches WHERE finished_at IS NULL AND report IS NULL AND bucket = ? "
            "ORDER BY started_at, id",
            (bucket,),
        )
        return [Batch(*row) for row in rows]

    def ended_early(self, bucket: str) -> list[Batch]:
        """Runs that were cut off and that the user has not gone on with: those not finished yet,
        and those whose records a sync finished (REMIND in their report)."""
        rows = self._rows(
            "SELECT id, source, collection, started_at, finished_at, files, bytes, report, "
            "bucket FROM batches WHERE bucket = ? AND ((finished_at IS NULL AND report IS NULL) "
            "OR instr(report, ?)) ORDER BY started_at, id",
            (bucket, REMIND),
        )
        return [Batch(*row) for row in rows]

    def went_on(self, bucket: str) -> None:
        """An archive run began: no reminder of the earlier ones any more."""
        if any(batch.report for batch in self.ended_early(bucket)):
            self._write(
                "UPDATE batches SET report = replace(report, ?, ?) WHERE bucket = ?",
                (REMIND, REMINDED, bucket),
            )

    def verified_in_batch(self, batch_id: str) -> list[VerifiedObject]:
        rows = self._rows(
            "SELECT id, key, collection, rel_path, size, sha256, mtime_ns, storage_class, "
            "s3_checksum, version_id FROM objects WHERE batch_id = ? AND status = ? ORDER BY id",
            (batch_id, STATUS_VERIFIED),
        )
        return [VerifiedObject(*row) for row in rows]

    def aliases_in_batch(self, batch_id: str) -> list[AliasRecord]:
        """Aliases recorded in the batch whose object is verified."""
        rows = self._rows(
            "SELECT o.key, a.collection, a.rel_path, a.mtime_ns, o.sha256 FROM aliases a "
            "JOIN objects o ON o.id = a.object_id WHERE a.batch_id = ? AND o.status = ? "
            "ORDER BY a.id",
            (batch_id, STATUS_VERIFIED),
        )
        return [AliasRecord(*row) for row in rows]

    def batch_ids(self) -> set[str]:
        return {str(row[0]) for row in self._rows("SELECT id FROM batches", ())}

    def batches_without_manifest(self, bucket: str) -> set[str]:
        """Archive runs that a rebuild knows only from the details of their files. Their manifest
        can still come: the computer writes it when it finishes the records of a run cut off."""
        rows = self._rows(
            "SELECT id FROM batches WHERE bucket = ? AND report = ?", (bucket, FROM_METADATA)
        )
        return {str(row[0]) for row in rows}

    def batch_count(self) -> int:
        return int(self._rows("SELECT COUNT(*) FROM batches", ())[0][0])

    def all_objects(self) -> list[ArchivedObject]:
        return self._objects(f"SELECT {_OBJECT} ORDER BY id", ())

    def recorded_variants(self, bucket: str | None) -> dict[int, set[str]]:
        """The variants recorded for each object in ``bucket``, by object id; every object of
        the bucket is a key, with an empty set when it has none."""
        found: dict[int, set[str]] = {}
        rows = self._rows(
            "SELECT o.id, t.variant FROM objects o LEFT JOIN thumbs t ON t.object_id = o.id "
            "WHERE o.bucket = ? ORDER BY o.id",
            (bucket,),
        )
        for object_id, variant in rows:
            variants = found.setdefault(object_id, set())
            if variant is not None:
                variants.add(variant)
        return found

    def objects_without_thumbs(self, bucket: str | None) -> list[ArchivedObject]:
        """Objects in ``bucket`` with no thumbnail recorded."""
        return self._objects(
            "SELECT " + _OBJECT + " o WHERE o.bucket = ? "  # noqa: S608 - fixed column list
            "AND NOT EXISTS (SELECT 1 FROM thumbs t WHERE t.object_id = o.id) ORDER BY id",
            (bucket,),
        )

    def image(self) -> bytes:
        """The whole catalog as the bytes of an SQLite file, read in one consistent step."""
        try:
            return bytes(self._db.serialize())
        except sqlite3.Error as error:
            raise _explain(error, self.path) from None

    def copy_to(self, target: Path) -> None:
        """Write a copy of the catalog to a new file. Never replaces an existing file."""
        try:
            with target.open("xb"):
                pass
        except FileExistsError:
            raise CatalogError(f"{target} already exists; it was not replaced.") from None
        except OSError as error:
            raise CatalogError(f"{target} cannot be written: {error.strerror or error}.") from None
        try:
            with closing(_connect(str(target))) as copy:
                self._db.backup(copy)
        except sqlite3.Error as error:
            raise _explain(error, target) from None

    def load_from(self, other: Catalog) -> None:
        """Replace this catalog's whole content with ``other``'s, in one transaction.

        SQLite's backup writes into the open file: no file is moved, renamed or deleted.
        """
        if self.read_only:
            raise CatalogError("The catalog was opened read-only; nothing was written.")
        try:
            other._db.backup(self._db)
        except sqlite3.Error as error:
            raise _explain(error, self.path) from None

    # One bucket's part

    def _bucket_rows(self, bucket: str) -> list[tuple[str, list[str], list[tuple[Any, ...]]]]:
        """The rows of ``bucket``, per table, parents first, in a fixed order.

        The column names are this IceDepot's own, never read from the file: a catalog can come
        from the bucket, and its names would otherwise become part of SQL statements.
        """
        found = []
        _check_columns(self._db, self.path or "The catalog copy")
        for table, sql in _BUCKET_TABLES:
            columns = list(_own_columns()[table])
            listed = ", ".join(f"t.{name}" for name in columns)
            rows = self._rows(sql.format(columns=listed), (bucket,) * sql.count("?"))
            found.append((table, columns, rows))
        return found

    def bucket_copy(self, bucket: str) -> Catalog:
        """A new in-memory catalog holding only the records of ``bucket`` (with their ids).

        Made the same way every time, so the same records give the same bytes whatever other
        buckets this catalog holds.
        """
        copy = open_in_memory()
        try:
            rows = self._bucket_rows(bucket)
            copy._db.execute("BEGIN IMMEDIATE")
            for table, columns, found in rows:
                copy._db.executemany(_insert_sql(table, columns), found)
            copy._db.execute("COMMIT")
        except sqlite3.Error as error:
            copy.close()
            raise _explain(error, self.path) from None
        except BaseException:
            copy.close()
            raise
        return copy

    def bucket_image(self, bucket: str) -> bytes:
        """The bytes of ``bucket_copy(bucket)``: what a snapshot of that bucket holds."""
        with self.bucket_copy(bucket) as copy:
            return copy.image()

    def replace_bucket(
        self,
        other: Catalog,
        bucket: str,
        check: Callable[[], None] | None = None,
        done: Callable[[], None] | None = None,
    ) -> list[str]:
        """Replace this catalog's records of ``bucket`` with ``other``'s, in one transaction.

        Records of other buckets, and objects with no bucket, are kept. A replaced object
        keeps its id when it is free here, else it gets a new one. No file is moved, renamed
        or deleted.

        ``other`` may come from the bucket (a snapshot, or a merge or rebuild of manifests),
        which a stolen everyday sign-in can write. So a thumbnail record whose key is not the
        standard one for its object's content and variant is left out. Returns those left
        out, as ``<object key>: <variant> <recorded key>``. A file whose place cannot be used
        is shown where it was archived.

        ``check`` runs once nothing else can write to this catalog, before anything is
        replaced; what it raises stops the replacement. ``done`` runs after it, still before
        anything else can write.
        """
        if self.read_only:
            raise CatalogError("The catalog was opened read-only; nothing was written.")
        incoming = {table: (columns, rows) for table, columns, rows in other._bucket_rows(bucket)}
        dropped = _drop_unexpected_thumbs(incoming)
        _drop_unusable_places(incoming)
        db = self._db
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                if check is not None:
                    check()
                for statement in _DROP_BUCKET:
                    db.execute(statement, (bucket,) * statement.count("?"))
                self._insert_bucket(incoming)
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise CatalogError(
                        "The catalog records of the bucket could not be replaced (records "
                        "pointing to missing records); the catalog is unchanged."
                    )
                if done is not None:
                    done()
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        except sqlite3.IntegrityError as error:
            raise CatalogError(
                f"The catalog records of the bucket could not be replaced: {error}. "
                "The catalog is unchanged."
            ) from None
        except sqlite3.Error as error:
            raise _explain(error, self.path) from None
        return dropped

    def _insert_bucket(self, incoming: dict[str, tuple[list[str], list[tuple[Any, ...]]]]) -> None:
        """Insert one bucket's rows, inside the caller's transaction."""
        db = self._db

        def insert(table: str, columns: list[str], row: Iterable[object]) -> int:
            return int(db.execute(_insert_sql(table, columns), tuple(row)).lastrowid or 0)

        columns, rows = incoming["batches"]
        db.executemany(_insert_sql("batches", columns, "INSERT OR IGNORE"), rows)
        for table in ("moves", "folders"):
            columns, rows = incoming[table]
            db.executemany(_insert_sql(table, columns), rows)
        columns, rows = incoming["objects"]
        at = columns.index("id")
        taken = {int(row[0]) for row in db.execute("SELECT id FROM objects")}
        ids: dict[int, int] = {}
        moved: list[tuple[Any, ...]] = []
        for row in rows:  # ids that are free here are kept
            if int(row[at]) in taken:
                moved.append(row)
                continue
            ids[int(row[at])] = insert("objects", columns, row)
        rest = [name for name in columns if name != "id"]
        for row in moved:  # the others get new ids
            values = [value for name, value in zip(columns, row, strict=True) if name != "id"]
            ids[int(row[at])] = insert("objects", rest, values)
        for table in ("aliases", "media", "thumbs"):
            columns, rows = incoming[table]
            kept = [name for name in columns if not (table == "aliases" and name == "id")]
            spot = columns.index("object_id")
            for row in rows:
                values = list(row)
                values[spot] = ids[int(row[spot])]
                insert(
                    table,
                    kept,
                    [value for name, value in zip(columns, values, strict=True) if name in kept],
                )

    # Writes

    def _execute(self, sql: str, params: Iterable[object]) -> sqlite3.Cursor:
        if self.read_only:
            raise CatalogError("The catalog was opened read-only; nothing was written.")
        try:
            with self._db:
                return self._db.execute(sql, tuple(params))
        except sqlite3.IntegrityError as error:
            raise CatalogError(f"The catalog refused the record: {error}.") from None
        except sqlite3.Error as error:
            raise _explain(error, self.path) from None

    def _write(self, sql: str, params: Iterable[object]) -> int:
        return int(self._execute(sql, params).lastrowid or 0)

    def _update_one(self, sql: str, params: Iterable[object], what: str) -> None:
        if self._execute(sql, params).rowcount != 1:
            raise CatalogError(f"{what} was not found in the catalog; nothing was changed.")

    def start_batch(
        self, batch_id: str, source: str, collection: str, bucket: str | None = None
    ) -> Batch:
        self._write(
            "INSERT INTO batches (id, source, collection, started_at, bucket) "
            "VALUES (?, ?, ?, ?, ?)",
            (batch_id, source, collection, _now(), bucket),
        )
        found = self.batch(batch_id)
        if found is None:  # pragma: no cover - the insert above succeeded
            raise CatalogError(f"Batch {batch_id} was not recorded.")
        return found

    def record_batch(
        self,
        batch_id: str,
        *,
        source: str,
        collection: str,
        started_at: str,
        bucket: str | None,
        files: int = 0,
        size: int = 0,
        report: str | None = None,
    ) -> None:
        """Record a batch as found in the bucket (catalog rebuild): no finish time is known.
        One recorded before, without its manifest, is replaced."""
        self._write(
            "INSERT INTO batches (id, source, collection, started_at, files, bytes, report, "
            "bucket) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET "
            "collection = excluded.collection, started_at = excluded.started_at, "
            "files = excluded.files, bytes = excluded.bytes, report = excluded.report",
            (batch_id, source, collection, started_at, files, size, report, bucket),
        )

    def add_object(
        self,
        *,
        bucket: str,
        key: str,
        collection: str,
        rel_path: str,
        size: int,
        sha256: str,
        mtime_ns: int,
        status: str = STATUS_UPLOADING,
        batch_id: str | None = None,
        source_path: str | None = None,
        storage_class: str | None = None,
        s3_checksum: str | None = None,
        version_id: str | None = None,
        mime: str | None = None,
        uploaded_at: str | None = None,
    ) -> ArchivedObject:
        """Record an object in ``bucket``; the region is read from IceDepot's bucket name."""
        if status not in STATUSES:
            raise CatalogError(f"Unknown object status {status!r}.")
        if not bucket:
            raise CatalogError("An object must be recorded in a bucket.")
        self._write(
            "INSERT INTO objects (bucket, region, key, collection, rel_path, size, sha256, "
            "mtime_ns, status, batch_id, source_path, storage_class, s3_checksum, version_id, "
            "mime, uploaded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                bucket,
                bucket_region(bucket),
                key,
                collection,
                rel_path,
                size,
                sha256,
                mtime_ns,
                status,
                batch_id,
                source_path,
                storage_class,
                s3_checksum,
                version_id,
                mime,
                uploaded_at,
            ),
        )
        found = self.object_by_key(key, bucket)
        if found is None:  # pragma: no cover - the insert above succeeded
            raise CatalogError(f"Object {key} was not recorded.")
        return found

    def add_alias(
        self,
        object_id: int,
        collection: str,
        rel_path: str,
        batch_id: str | None = None,
        mtime_ns: int | None = None,
    ) -> None:
        """Record another path of an object, with the modified time of the file found there."""
        self._write(
            "INSERT INTO aliases (object_id, collection, rel_path, batch_id, mtime_ns) "
            "VALUES (?, ?, ?, ?, ?)",
            (object_id, collection, rel_path, batch_id, mtime_ns),
        )

    def reuse_for_upload(
        self,
        object_id: int,
        *,
        key: str,
        mtime_ns: int,
        batch_id: str,
        source_path: str | None,
        version_id: str | None,
    ) -> None:
        """Point an unfinished (``uploading`` or ``missing``) object at its new upload.

        A verified object is never changed: its key and record stay as they are. The file is
        shown where it is archived from, as any new file is.
        """
        self._update_one(
            "UPDATE objects SET key = ?, mtime_ns = ?, batch_id = ?, source_path = ?, "
            "version_id = ?, status = ?, shown_collection = NULL, shown_path = NULL "
            "WHERE id = ? AND status != ?",
            (
                key,
                mtime_ns,
                batch_id,
                source_path,
                version_id,
                STATUS_UPLOADING,
                object_id,
                STATUS_VERIFIED,
            ),
            f"An unfinished object with id {object_id}",
        )

    def mark_verified(
        self,
        object_id: int,
        *,
        storage_class: str,
        s3_checksum: str,
        version_id: str | None,
        uploaded_at: str | None = None,
    ) -> None:
        """Record that S3 holds the object with the expected size and checksums."""
        self._update_one(
            "UPDATE objects SET status = ?, storage_class = ?, s3_checksum = ?, version_id = ?, "
            "uploaded_at = ? WHERE id = ?",
            (
                STATUS_VERIFIED,
                storage_class,
                s3_checksum,
                version_id,
                uploaded_at or _now(),
                object_id,
            ),
            f"The object with id {object_id}",
        )

    def finish_batch(self, batch_id: str, *, files: int, size: int, report: str) -> None:
        self._update_one(
            "UPDATE batches SET finished_at = ?, files = ?, bytes = ?, report = ? WHERE id = ?",
            (_now(), files, size, report, batch_id),
            f"Batch {batch_id}",
        )

    def record_seen(self, record: PathRecord, mtime_ns: int) -> None:
        """Record the modified time of a file just confirmed by its hash at that path.

        For an alias the alias's time is replaced. For the object's own path only
        ``seen_mtime_ns`` changes: the time recorded at upload stays as it was.
        """
        if record.alias_id is not None:
            self._update_one(
                "UPDATE aliases SET mtime_ns = ? WHERE id = ?",
                (mtime_ns, record.alias_id),
                f"The alias with id {record.alias_id}",
            )
        else:
            self._update_one(
                "UPDATE objects SET seen_mtime_ns = ? WHERE id = ? AND status = ?",
                (mtime_ns, record.object_id, STATUS_VERIFIED),
                f"The verified object with id {record.object_id}",
            )

    def set_media(self, object_id: int, media: Media) -> None:
        """Record an object's media metadata, replacing an earlier record for it."""
        self._write(
            "INSERT OR REPLACE INTO media (object_id, kind, captured_at, captured_from, width, "
            "height, duration_s, camera, lens, lat, lon) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                object_id,
                media.kind,
                media.captured_at,
                media.captured_from,
                media.width,
                media.height,
                media.duration_s,
                media.camera,
                media.lens,
                media.lat,
                media.lon,
            ),
        )

    def add_thumb(self, object_id: int, variant: str, key: str, size: int) -> None:
        """Record a thumbnail of an object, replacing an earlier one of the same variant."""
        self._write(
            "INSERT OR REPLACE INTO thumbs (object_id, variant, key, bytes) VALUES (?, ?, ?, ?)",
            (object_id, variant, key, size),
        )

    def _in_one_step(self, work: Callable[[sqlite3.Connection], object]) -> None:
        """Run several writes in one transaction: all of them, or none."""
        if self.read_only:
            raise CatalogError("The catalog was opened read-only; nothing was written.")
        db = self._db
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                work(db)
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        except sqlite3.Error as error:
            raise _explain(error, self.path) from None

    def remove_object(self, object_id: int) -> None:
        """Remove an object's records (thumbnails, media, aliases, the object), in one step.

        Only for an object deleted from the archive (specs/archive-delete). Its batch stays.
        The search index follows by its triggers."""
        self.remove_objects([object_id])

    def remove_objects(self, object_ids: Iterable[int]) -> None:
        """``remove_object`` for several objects, in one step: all of them, or none."""
        ids = list(object_ids)

        def remove(db: sqlite3.Connection) -> None:
            for object_id in ids:
                for table in ("thumbs", "media", "aliases"):
                    db.execute(
                        f"DELETE FROM {table} WHERE object_id = ?",  # noqa: S608 - fixed names
                        (object_id,),
                    )
                if db.execute("DELETE FROM objects WHERE id = ?", (object_id,)).rowcount != 1:
                    raise CatalogError(
                        f"The object with id {object_id} was not found in the catalog; "
                        "nothing was changed."
                    )

        self._in_one_step(remove)

    def remove_alias(self, object_id: int, collection: str, rel_path: str) -> None:
        """Remove one other path of an object (specs/remove-path); the object stays."""
        self._write(
            "DELETE FROM aliases WHERE object_id = ? AND collection = ? AND rel_path = ?",
            (object_id, collection, rel_path),
        )

    def remove_aliases(self, bucket: str, paths: Iterable[tuple[str, str, str]]) -> None:
        """Remove other paths of objects of ``bucket``, each as (key, collection, path), in one
        step; the objects stay."""
        rows = [(collection, path, bucket, key) for key, collection, path in paths]

        def remove(db: sqlite3.Connection) -> None:
            db.executemany(
                "DELETE FROM aliases WHERE collection = ? AND rel_path = ? "
                "AND object_id = (SELECT id FROM objects WHERE bucket = ? AND key = ?)",
                rows,
            )

        self._in_one_step(remove)

    def set_places(
        self,
        bucket: str,
        found: Iterable[tuple[str, str, str]],
        records: Mapping[str, bool] | None = None,
        check: Callable[[], None] | None = None,
        folders: Iterable[tuple[str, str]] | None = None,
        made: Iterable[tuple[str, str]] = (),
        gone: Iterable[tuple[str, str]] = (),
    ) -> int:
        """Show files at a place, each as (key, collection, path), in one step. Returns how
        many are in the catalog.

        ``records`` are the move records that say so, as ``move_records`` gives them. ``check``
        runs once nothing else can write to this catalog; what it raises changes nothing.
        ``folders``, when given, are from then on all the folders the user made. ``made`` are
        added to them and ``gone`` taken out, and the others stay as they are then.

        Only the place changes: the path the file was archived from and its key stay. A place
        that is that path is not recorded: the file is back where it was."""
        if self.read_only:
            raise CatalogError("The catalog was opened read-only; nothing was written.")
        rows = [
            {"collection": collection, "path": path, "bucket": bucket, "key": key}
            for key, collection, path in found
        ]
        db = self._db
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                if check is not None:
                    check()
                db.executemany(
                    "INSERT INTO moves (bucket, record, applied) VALUES (?, ?, ?) "
                    "ON CONFLICT (bucket, record) DO UPDATE SET applied = excluded.applied",
                    [(bucket, name, int(done)) for name, done in (records or {}).items()],
                )
                changed = db.executemany(
                    "UPDATE objects SET "
                    "shown_collection = CASE WHEN collection = :collection AND rel_path = :path "
                    "THEN NULL ELSE :collection END, "
                    "shown_path = CASE WHEN collection = :collection AND rel_path = :path "
                    "THEN NULL ELSE :path END "
                    "WHERE bucket = :bucket AND key = :key",
                    rows,
                ).rowcount
                if folders is not None:
                    db.execute("DELETE FROM folders WHERE bucket = ?", (bucket,))
                    made = folders
                db.executemany(
                    "DELETE FROM folders WHERE bucket = ? AND collection = ? AND path = ?",
                    [(bucket, *folder) for folder in gone],
                )
                db.executemany(
                    "INSERT OR IGNORE INTO folders (bucket, collection, path) VALUES (?, ?, ?)",
                    [(bucket, *folder) for folder in made],
                )
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        except sqlite3.Error as error:
            raise _explain(error, self.path) from None
        return max(0, changed)

    def set_status(self, object_id: int, status: str) -> None:
        if status not in STATUSES:
            raise CatalogError(f"Unknown object status {status!r}.")
        self._write("UPDATE objects SET status = ? WHERE id = ?", (status, object_id))

    def set_missing(self, object_ids: Iterable[int]) -> None:
        """Record several objects as missing, in one step."""
        rows = [(STATUS_MISSING, object_id) for object_id in object_ids]
        self._in_one_step(
            lambda db: db.executemany("UPDATE objects SET status = ? WHERE id = ?", rows)
        )


def _connect(target: str, *, uri: bool = False) -> sqlite3.Connection:
    connection = sqlite3.connect(target, uri=uri, isolation_level=None, timeout=BUSY_TIMEOUT_S)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _explain(error: sqlite3.Error, path: Path | None) -> CatalogError:
    """A message for an SQLite error that never gives advice that could lose records.

    Only a file that is not an SQLite database is called "not a catalog". A locked catalog
    or one with a leftover journal must stay where it is, next to its journal.
    """
    code = getattr(error, "sqlite_errorcode", None)
    if code == SQLITE_NOTADB:
        return CatalogError(
            f"{path} is not an IceDepot catalog (not an SQLite database). "
            "Move it away to start a new catalog."
        )
    if code is not None and code & 0xFF in (SQLITE_BUSY, SQLITE_LOCKED):
        return CatalogBusy(
            f"{path} is in use by another IceDepot or another program. "
            "Close it and try again. Do not move or delete the catalog."
        )
    if code == SQLITE_READONLY_ROLLBACK:
        return CatalogError(
            f"{path} has unfinished changes from an IceDepot that stopped while writing "
            f"(saved in {path.name if path else 'the catalog'}-journal next to it). "
            "Keep both files where they are: IceDepot finishes the recovery the next time "
            "it opens the catalog for writing. Do not move or delete either file."
        )
    return CatalogError(f"{path} cannot be used: {error}. Do not move or delete the catalog.")


def _version(connection: sqlite3.Connection) -> int:
    return int(connection.execute("PRAGMA user_version").fetchone()[0])


def _check_identity(connection: sqlite3.Connection, path: Path | None) -> int:
    """Return the schema version, after checking the file is an IceDepot catalog we know."""
    application_id = int(connection.execute("PRAGMA application_id").fetchone()[0])
    if application_id not in (0, APPLICATION_ID):
        raise CatalogError(
            f"{path} is an SQLite database of another program, not an IceDepot catalog. "
            "Move it away to start a new catalog."
        )
    version = _version(connection)
    if version > SCHEMA_VERSION:
        raise CatalogError(
            f"{path} was made by a newer IceDepot (catalog version {version}, this IceDepot "
            f"knows up to {SCHEMA_VERSION}). Update IceDepot to use it."
        )
    return version


def _migrate(connection: sqlite3.Connection, path: Path | None) -> None:
    """Bring the catalog to SCHEMA_VERSION in one transaction.

    Foreign keys are off during the upgrade, as SQLite needs to rebuild a table that others
    refer to (they can only be switched outside a transaction), and every reference is
    checked before the upgrade commits.
    """
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        _upgrade(connection, path)
    finally:
        connection.execute("PRAGMA foreign_keys = ON")


def _upgrade(connection: sqlite3.Connection, path: Path | None) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        version = _check_identity(connection, path)
        if version == SCHEMA_VERSION:
            connection.execute("COMMIT")
            return
        for number in range(version, SCHEMA_VERSION):
            for statement in _statements(MIGRATIONS[number]):
                connection.execute(statement)
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise CatalogError(
                f"{path or 'The catalog'} has records that point to missing records; it was "
                "not upgraded and is unchanged. Do not move or delete the catalog."
            )
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.execute("COMMIT")
    except BaseException:
        # A failed statement can end the transaction itself; never hide the first error.
        if connection.in_transaction:
            connection.execute("ROLLBACK")
        raise


def _statements(script: str) -> Iterator[str]:
    """Split a migration script into complete statements.

    A trigger body holds semicolons of its own, so parts are joined until SQLite says the
    statement is complete.
    """
    pending = ""
    for part in script.split(";"):
        pending += part + ";"
        if sqlite3.complete_statement(pending):
            if pending.strip(" \t\r\n;"):
                yield pending
            pending = ""
    if pending.strip(" \t\r\n;"):
        yield pending


def open_catalog(folder: Path | None = None) -> Catalog:
    """Open the catalog for writing, creating, recovering and upgrading it as needed."""
    path = catalog_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        connection = _connect(str(path))
    except sqlite3.Error as error:
        raise _explain(error, path) from None
    try:
        _check_identity(connection, path)
        _migrate(connection, path)
    except sqlite3.Error as error:
        connection.close()
        raise _explain(error, path) from None
    except BaseException:
        connection.close()
        raise
    return Catalog(connection, path, read_only=False)


def open_read_only(folder: Path | None = None) -> Catalog:
    """Open the catalog without creating or changing anything on disk.

    A missing catalog gives an empty in-memory one. An older schema is upgraded in an
    in-memory copy only.
    """
    path = catalog_path(folder)
    if not path.exists():
        memory = _connect(":memory:")
        _migrate(memory, None)
        memory.execute("PRAGMA query_only = ON")
        return Catalog(memory, None, read_only=True)
    try:
        connection = _connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as error:
        raise _explain(error, path) from None
    try:
        version = _check_identity(connection, path)
        if version < SCHEMA_VERSION:
            memory = _connect(":memory:")
            with closing(connection):
                connection.backup(memory)
            _migrate(memory, path)
            connection = memory
        connection.execute("PRAGMA query_only = ON")
    except sqlite3.Error as error:
        connection.close()
        raise _explain(error, path) from None
    except BaseException:
        connection.close()
        raise
    return Catalog(connection, path, read_only=True)


def open_in_memory() -> Catalog:
    """An empty catalog in memory, at the current schema, for writing."""
    memory = _connect(":memory:")
    _migrate(memory, None)
    return Catalog(memory, None, read_only=False)


def from_image(data: bytes, name: str = "the catalog copy") -> Catalog:
    """Open a catalog from the bytes of its file, in memory, for writing.

    Checked as a file is (IceDepot's application ID, a known schema version) and with SQLite's
    integrity check; an older version is upgraded in memory. ``name`` is used in messages.
    """
    memory = _connect(":memory:")
    label = Path(name)
    try:
        memory.deserialize(data)
        application_id = int(memory.execute("PRAGMA application_id").fetchone()[0])
        if application_id != APPLICATION_ID:
            raise CatalogError(f"{name} is not an IceDepot catalog.")
        _check_identity(memory, label)
        check = memory.execute("PRAGMA integrity_check").fetchall()
        if [str(row[0]) for row in check] != ["ok"]:
            raise CatalogError(f"{name} is damaged (SQLite integrity check failed).")
        _migrate(memory, label)
        _check_columns(memory, name)
    except sqlite3.Error as error:
        memory.close()
        raise CatalogError(f"{name} is not a usable IceDepot catalog: {error}.") from None
    except BaseException:
        memory.close()
        raise
    return Catalog(memory, None, read_only=False)
