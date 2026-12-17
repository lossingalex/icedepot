# SPDX-License-Identifier: Apache-2.0
"""The local catalog: one SQLite file in the app data folder (SPEC section 8).

It records archived objects, the other paths where their content was found (aliases) and
archive batches. The schema version is kept in ``PRAGMA user_version``; each entry of
``MIGRATIONS`` takes the file one version up. Tables for media, thumbnails, jobs, restores and
search are added by the pieces that use them, as new migrations.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from icedepot.core import config

CATALOG_FILE = "catalog.sqlite"

STATUS_UPLOADING = "uploading"
STATUS_VERIFIED = "verified"
STATUS_MISSING = "missing"
STATUSES = (STATUS_UPLOADING, STATUS_VERIFIED, STATUS_MISSING)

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
)
SCHEMA_VERSION = len(MIGRATIONS)


class CatalogError(Exception):
    """The catalog cannot be opened or used."""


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


def catalog_path(folder: Path | None = None) -> Path:
    return (folder or config.data_dir()) / CATALOG_FILE


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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

    def _objects(self, sql: str, params: Iterable[object]) -> list[ArchivedObject]:
        rows = self._db.execute(sql, tuple(params)).fetchall()
        return [ArchivedObject(*row) for row in rows]

    def object_by_key(self, key: str) -> ArchivedObject | None:
        found = self._objects(
            "SELECT id, key, collection, rel_path, size, sha256, mtime_ns, status, batch_id "
            "FROM objects WHERE key = ?",
            (key,),
        )
        return found[0] if found else None

    def verified_by_sha256(self, sha256: str) -> ArchivedObject | None:
        """The oldest verified object with this content, or None."""
        found = self._objects(
            "SELECT id, key, collection, rel_path, size, sha256, mtime_ns, status, batch_id "
            "FROM objects WHERE sha256 = ? AND status = ? "
            "ORDER BY id LIMIT 1",
            (sha256, STATUS_VERIFIED),
        )
        return found[0] if found else None

    def objects_at_path(self, collection: str, rel_path: str) -> list[ArchivedObject]:
        """Every object found at this path, as its own path or as an alias."""
        return self._objects(
            "SELECT o.id, o.key, o.collection, o.rel_path, o.size, o.sha256, o.mtime_ns, "
            "o.status, o.batch_id FROM objects o WHERE o.collection = ? AND o.rel_path = ? "
            "UNION SELECT o.id, o.key, o.collection, o.rel_path, o.size, o.sha256, o.mtime_ns, "
            "o.status, o.batch_id FROM objects o JOIN aliases a ON a.object_id = o.id "
            "WHERE a.collection = ? AND a.rel_path = ? ORDER BY 1",
            (collection, rel_path, collection, rel_path),
        )

    def keys_with_prefix(self, prefix: str) -> set[str]:
        rows = self._db.execute(
            "SELECT key FROM objects WHERE key LIKE ? ESCAPE '\\'", (_escape_like(prefix) + "%",)
        ).fetchall()
        # LIKE is case-insensitive for ASCII in SQLite; keys are case-sensitive.
        return {row[0] for row in rows if row[0].startswith(prefix)}

    def batch(self, batch_id: str) -> Batch | None:
        row = self._db.execute(
            "SELECT id, source, collection, started_at, finished_at, files, bytes, report "
            "FROM batches WHERE id = ?",
            (batch_id,),
        ).fetchone()
        return Batch(*row) if row else None

    def object_count(self) -> int:
        return int(self._db.execute("SELECT COUNT(*) FROM objects").fetchone()[0])

    # Writes

    def _write(self, sql: str, params: Iterable[object]) -> int:
        if self.read_only:
            raise CatalogError("The catalog was opened read-only; nothing was written.")
        try:
            with self._db:
                cursor = self._db.execute(sql, tuple(params))
        except sqlite3.IntegrityError as error:
            raise CatalogError(f"The catalog refused the record: {error}.") from None
        except sqlite3.OperationalError as error:
            raise CatalogError(f"The catalog cannot be written: {error}.") from None
        return int(cursor.lastrowid or 0)

    def start_batch(self, batch_id: str, source: str, collection: str) -> Batch:
        self._write(
            "INSERT INTO batches (id, source, collection, started_at) VALUES (?, ?, ?, ?)",
            (batch_id, source, collection, _now()),
        )
        found = self.batch(batch_id)
        if found is None:  # pragma: no cover - the insert above succeeded
            raise CatalogError(f"Batch {batch_id} was not recorded.")
        return found

    def add_object(
        self,
        *,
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
        if status not in STATUSES:
            raise CatalogError(f"Unknown object status {status!r}.")
        self._write(
            "INSERT INTO objects (key, collection, rel_path, size, sha256, mtime_ns, status, "
            "batch_id, source_path, storage_class, s3_checksum, version_id, mime, uploaded_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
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
        found = self.object_by_key(key)
        if found is None:  # pragma: no cover - the insert above succeeded
            raise CatalogError(f"Object {key} was not recorded.")
        return found

    def add_alias(
        self, object_id: int, collection: str, rel_path: str, batch_id: str | None = None
    ) -> None:
        self._write(
            "INSERT INTO aliases (object_id, collection, rel_path, batch_id) VALUES (?, ?, ?, ?)",
            (object_id, collection, rel_path, batch_id),
        )

    def set_status(self, object_id: int, status: str) -> None:
        if status not in STATUSES:
            raise CatalogError(f"Unknown object status {status!r}.")
        self._write("UPDATE objects SET status = ? WHERE id = ?", (status, object_id))


def _connect(target: str, *, uri: bool = False) -> sqlite3.Connection:
    connection = sqlite3.connect(target, uri=uri, isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _version(connection: sqlite3.Connection, path: Path | None) -> int:
    try:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])
    except sqlite3.DatabaseError:
        raise CatalogError(
            f"{path} is not an IceDepot catalog (not an SQLite database). "
            "Move it away to start a new catalog."
        ) from None


def _check_not_newer(version: int, path: Path | None) -> None:
    if version > SCHEMA_VERSION:
        raise CatalogError(
            f"{path} was made by a newer IceDepot (catalog version {version}, this IceDepot "
            f"knows up to {SCHEMA_VERSION}). Update IceDepot to use it."
        )


def _migrate(connection: sqlite3.Connection, path: Path | None) -> None:
    """Bring the catalog to SCHEMA_VERSION in one transaction."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        version = _version(connection, path)
        _check_not_newer(version, path)
        if version == SCHEMA_VERSION:
            connection.execute("COMMIT")
            return
        for number in range(version, SCHEMA_VERSION):
            for statement in _statements(MIGRATIONS[number]):
                connection.execute(statement)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise


def _statements(script: str) -> Iterator[str]:
    """Split a migration script on semicolons (none appear inside the statements)."""
    for part in script.split(";"):
        if part.strip():
            yield part


def open_catalog(folder: Path | None = None) -> Catalog:
    """Open the catalog for writing, creating and upgrading it as needed."""
    path = catalog_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        connection = _connect(str(path))
    except sqlite3.Error as error:
        raise CatalogError(f"{path} cannot be opened: {error}.") from None
    try:
        _check_not_newer(_version(connection, path), path)
        _migrate(connection, path)
    except sqlite3.DatabaseError as error:
        connection.close()
        raise CatalogError(f"{path} cannot be used: {error}.") from None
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
        raise CatalogError(f"{path} cannot be opened: {error}.") from None
    try:
        version = _version(connection, path)
        _check_not_newer(version, path)
        if version < SCHEMA_VERSION:
            memory = _connect(":memory:")
            with closing(connection):
                connection.backup(memory)
            _migrate(memory, path)
            connection = memory
        connection.execute("PRAGMA query_only = ON")
    except sqlite3.DatabaseError as error:
        connection.close()
        raise CatalogError(f"{path} cannot be used: {error}.") from None
    except BaseException:
        connection.close()
        raise
    return Catalog(connection, path, read_only=True)
