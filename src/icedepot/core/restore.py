# SPDX-License-Identifier: Apache-2.0
"""Restore baskets, restore requests and their status (SPEC 4.4, 5.3 steps 1 to 3).

Baskets live in their own local file, ``restores.sqlite`` in the app data folder, apart from
the catalog: the catalog is copied between computers and compared by content (SPEC 8.1), and a
basket must neither make it look changed nor be lost when another computer's copy replaces it.
Each bucket has one open basket. Requesting it writes the basket file ``_restores/<id>.json``
(never replacing an object), then asks S3 to restore each file; the setup stack's email function
reads that file to send one summary when every file is ready. It marks each restored file in
``_restores/<id>/ready/``; S3 sends no event for a file that was already restored or is not in
an archive storage class, so the request writes those markers itself. Status comes from S3
itself (HeadObject's ``Restore`` header).

Nothing under ``data/`` is written, replaced or deleted: a restore makes a temporary copy and
leaves the archived object as it is. No local file is touched besides ``restores.sqlite``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import sqlite3
from collections.abc import Callable, Collection, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from dataclasses import replace as _with  # a copy, not a file move
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import auth, browse, config, cost, live_photos, places, search
from icedepot.core.catalog import STATUS_VERIFIED, Catalog

log = logging.getLogger(__name__)

STORE_FILE = "restores.sqlite"
BASKETS_PREFIX = "_restores/"
MAX_FILES = 1000
WORKERS = 8
LAYOUT = "1"

# Item states (design decision 4).
IN_BASKET = "basket"
REQUESTED = "requested"
READY = "ready"
EXPIRED = "expired"
FAILED = "failed"
STATES = (IN_BASKET, REQUESTED, READY, EXPIRED, FAILED)

# Download states (specs/restore-downloads).
DOWNLOADING = "downloading"
VERIFIED = "verified"
DAMAGED = "damaged"
DOWNLOAD_FAILED = "failed"

# Overall state of a requested basket.
OPEN = "open"
WAITING = "waiting"
PARTLY_READY = "partly ready"
ALL_READY = "ready"
ALL_EXPIRED = "expired"
SOME_FAILED = "some failed"

_MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE baskets (
        id TEXT PRIMARY KEY,
        bucket TEXT NOT NULL,
        created_at TEXT NOT NULL,
        requested_at TEXT,
        tier TEXT,
        days INTEGER,
        ready_by TEXT,
        checked_at TEXT
    );
    CREATE UNIQUE INDEX baskets_one_open ON baskets(bucket) WHERE requested_at IS NULL;
    CREATE TABLE items (
        basket_id TEXT NOT NULL REFERENCES baskets(id),
        key TEXT NOT NULL,
        collection TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        size INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('basket', 'requested', 'ready', 'expired', 'failed')),
        added_at TEXT NOT NULL,
        requested_at TEXT,
        ready_at TEXT,
        expires_at TEXT,
        error TEXT,
        PRIMARY KEY (basket_id, key)
    );
    """,
    """
    CREATE TABLE downloads (
        basket_id TEXT NOT NULL REFERENCES baskets(id),
        key TEXT NOT NULL,
        path TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('downloading', 'verified', 'damaged', 'failed')),
        started_at TEXT NOT NULL,
        finished_at TEXT,
        error TEXT,
        earlier TEXT,
        PRIMARY KEY (basket_id, key)
    );
    CREATE TABLE fetched (
        month TEXT PRIMARY KEY,
        bytes INTEGER NOT NULL
    );
    """,
    # Which file a download writes (device and file number), so a resume never appends to
    # another file put at the same path. Rows from before have none and are never resumed.
    """
    ALTER TABLE downloads ADD COLUMN file_id TEXT;
    """,
)

_ID = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{6}$")
_ONGOING = re.compile(r'ongoing-request\s*=\s*"(true|false)"', re.IGNORECASE)
_EXPIRY = re.compile(r'expiry-date\s*=\s*"([^"]+)"', re.IGNORECASE)
_NOT_FOUND = frozenset({"404", "NoSuchKey", "NotFound"})
_IN_PROGRESS = "RestoreAlreadyInProgress"
_NOT_ARCHIVED = "InvalidObjectState"
_KEY_TAKEN = frozenset({"PreconditionFailed", "412"})

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _text(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _moment(text: str | None) -> datetime | None:
    """The time in a record (``_text``), or None when it holds none that can be read."""
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


class RestoreError(Exception):
    """A basket could not be changed, requested or checked. The message says why."""


class StoreError(RestoreError):
    """The restore file could not be opened, read or written. The message holds the
    system's own error text, so web pages log it instead of showing it."""


@dataclass(frozen=True)
class Item:
    """A file of a basket and where its restore stands."""

    key: str
    collection: str
    path: str
    size: int
    sha256: str
    state: str
    requested_at: str | None = None
    ready_at: str | None = None
    expires_at: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class Download:
    """Where one file's download stands. ``earlier`` lists damaged copies left on disk."""

    key: str
    path: str
    state: str
    started_at: str
    finished_at: str | None = None
    error: str | None = None
    earlier: tuple[str, ...] = ()
    file_id: str | None = None


@dataclass(frozen=True)
class Basket:
    """A basket and its files. ``requested_at`` is None for the open basket."""

    id: str
    bucket: str
    created_at: str
    requested_at: str | None
    tier: str | None
    days: int | None
    ready_by: str | None
    checked_at: str | None
    items: list[Item]

    @property
    def files(self) -> int:
        return len(self.items)

    @property
    def bytes(self) -> int:
        return sum(item.size for item in self.items)

    @property
    def basket_key(self) -> str:
        return basket_key(self.id)

    def counts(self) -> dict[str, int]:
        found = dict.fromkeys(STATES, 0)
        for item in self.items:
            found[item.state] += 1
        return found

    @property
    def state(self) -> str:
        """The overall state: open, waiting, partly ready, ready, expired or some failed."""
        if self.requested_at is None:
            return OPEN
        counts = self.counts()
        if counts[FAILED]:
            return SOME_FAILED
        if self.items and counts[READY] == len(self.items):
            return ALL_READY
        if self.items and counts[EXPIRED] == len(self.items):
            return ALL_EXPIRED
        if counts[READY]:
            return PARTLY_READY
        return WAITING

    @property
    def earliest_expiry(self) -> str | None:
        times = [item.expires_at for item in self.items if item.state == READY and item.expires_at]
        return min(times) if times else None


@dataclass
class Added:
    """What adding files did."""

    added: int = 0
    already: int = 0
    not_archived: list[str] = field(default_factory=list)
    left_out: int = 0
    underway: int = 0  # of a whole folder, month or search: being restored or ready already

    def summary(self) -> str:
        parts = [f"{_files(self.added)} added to the restore basket."]
        if self.already:
            parts.append(f"{_files(self.already)} already in it.")
        if self.underway:
            parts.append(f"{_files(self.underway)} already being restored or ready to download.")
        if self.not_archived:
            parts.append(f"{_files(len(self.not_archived))} not archived in this bucket.")
        if self.left_out:
            parts.append(
                f"{_files(self.left_out)} left out: a basket holds at most {MAX_FILES:,} files. "
                "Request this restore first, then add the rest. You can add the same folder, month "
                "or search again: only what is missing is added."
            )
        return " ".join(parts)


@dataclass
class Requested:
    """What a restore request did."""

    basket: Basket
    requested: int = 0
    ready: int = 0
    failed: int = 0
    basket_file_written: bool = False
    moved: int = 0
    next_basket: str | None = None
    unmarked: int = 0  # ready files whose email marker could not be written


def _files(count: int) -> str:
    return f"{count} file" if count == 1 else f"{count} files"


def month_of(moment: datetime) -> str:
    """The calendar month (UTC) a moment falls in, as ``YYYY-MM``."""
    return f"{moment.astimezone(UTC):%Y-%m}"


def next_month_start(moment: datetime) -> date:
    """The first day of the month after ``moment`` (UTC)."""
    day = moment.astimezone(UTC).date()
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def gigabytes(size: int) -> str:
    """A size in GB (10^9 bytes, as AWS bills), for messages."""
    return f"{size / 10**9:,.1f} GB"


def store_path(folder: Path | None = None) -> Path:
    return (folder or config.data_dir()) / STORE_FILE


def basket_key(basket_id: str) -> str:
    return f"{BASKETS_PREFIX}{basket_id}.json"


def ready_marker_key(basket_id: str, key: str) -> str:
    """The email function's marker that ``key`` is ready in a basket (same rule as the stack)."""
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return f"{BASKETS_PREFIX}{basket_id}/ready/{digest}"


def still_archived(cat: Catalog, bucket: str, keys: Iterable[str]) -> set[str]:
    """Those of ``keys`` that the catalog holds as verified files of ``bucket``."""
    found = ((key, cat.object_by_key(key, bucket)) for key in keys)
    return {key for key, obj in found if obj is not None and obj.status == STATUS_VERIFIED}


def forget_deleted(bucket: str, keys: Collection[str]) -> None:
    """Take files just deleted from the archive out of the open basket. Never raises: the basket
    is looked at again when it is shown and when it is requested."""
    if not keys or not store_path().exists():
        return
    try:
        with open_store() as store:
            store.remove(bucket, keys)
    except RestoreError as error:
        log.warning("Deleted files not taken out of the restore basket: %s", error)


def new_basket_id(clock: Clock = _utc_now) -> str:
    return f"{clock().astimezone(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"


def valid_basket_id(text: str) -> bool:
    return bool(_ID.match(text))


class Store:
    """The local restore file. Use ``open_store``; close it when done."""

    def __init__(self, connection: sqlite3.Connection, path: Path | None) -> None:
        self._db = connection
        self.path = path

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _rows(self, sql: str, params: Iterable[object] = ()) -> list[tuple[Any, ...]]:
        try:
            return list(self._db.execute(sql, tuple(params)).fetchall())
        except sqlite3.Error as error:
            raise StoreError(f"The restore file cannot be read: {error}.") from None

    def _write(self, statements: Iterable[tuple[str, Iterable[object]]]) -> None:
        try:
            with self._db:
                for sql, params in statements:
                    self._db.execute(sql, tuple(params))
        except sqlite3.Error as error:
            raise StoreError(f"The restore file cannot be written: {error}.") from None

    # Baskets

    def open_id(self, bucket: str) -> str | None:
        rows = self._rows(
            "SELECT id FROM baskets WHERE bucket = ? AND requested_at IS NULL", (bucket,)
        )
        return str(rows[0][0]) if rows else None

    def open_basket(self, bucket: str, clock: Clock = _utc_now) -> Basket:
        """The open basket of ``bucket``, made empty when there is none yet."""
        if self.open_id(bucket) is None:
            self._write(
                [
                    (
                        "INSERT INTO baskets (id, bucket, created_at) VALUES (?, ?, ?)",
                        (new_basket_id(clock), bucket, _text(clock())),
                    )
                ]
            )
        basket_id = self.open_id(bucket)
        assert basket_id is not None  # noqa: S101 - just inserted
        found = self.basket(basket_id)
        assert found is not None  # noqa: S101
        return found

    def basket(self, basket_id: str) -> Basket | None:
        rows = self._rows(
            "SELECT id, bucket, created_at, requested_at, tier, days, ready_by, checked_at "
            "FROM baskets WHERE id = ?",
            (basket_id,),
        )
        if not rows:
            return None
        items = [
            Item(*row)
            for row in self._rows(
                "SELECT key, collection, rel_path, size, sha256, state, requested_at, ready_at, "
                "expires_at, error FROM items WHERE basket_id = ? "
                "ORDER BY collection COLLATE NOCASE, rel_path COLLATE NOCASE, key",
                (basket_id,),
            )
        ]
        row = rows[0]
        return Basket(
            id=row[0],
            bucket=row[1],
            created_at=row[2],
            requested_at=row[3],
            tier=row[4],
            days=row[5],
            ready_by=row[6],
            checked_at=row[7],
            items=items,
        )

    def requested(self, bucket: str | None = None) -> list[Basket]:
        """Requested baskets, newest first; of one bucket when given."""
        sql = "SELECT id FROM baskets WHERE requested_at IS NOT NULL"
        params: list[object] = []
        if bucket is not None:
            sql += " AND bucket = ?"
            params.append(bucket)
        ids = [str(row[0]) for row in self._rows(sql + " ORDER BY requested_at DESC, id", params)]
        return [basket for basket in (self.basket(i) for i in ids) if basket is not None]

    # Filling the open basket

    def add(
        self,
        cat: Catalog,
        bucket: str,
        object_ids: Iterable[int] = (),
        clock: Clock = _utc_now,
        *,
        whole: Iterable[int] = (),
    ) -> Added:
        """Add catalog objects by id. Only verified objects of ``bucket`` are added.

        ``object_ids`` are files chosen one by one. ``whole`` are those of a folder, a month or a
        search: the ones already being restored or ready are left out, so what did not fit in one
        basket comes with the next one. The other part of a Live Photo is added with each part
        (core.live_photos).
        """
        object_ids = live_photos.with_partners(cat, object_ids)
        together = live_photos.with_partners(cat, whole)
        chosen = set(object_ids)
        underway = file_states(self, bucket, clock()) if together else {}
        basket = self.open_basket(bucket, clock)
        inside = {item.key for item in basket.items}
        result = Added()
        rows: list[tuple[str, Iterable[object]]] = []
        now = _text(clock())
        wanted = list(_unique([*object_ids, *together]))
        # Read at once: a folder can hold a hundred thousand files.
        archived = cat.query(
            "SELECT id, key FROM objects WHERE bucket = ? AND status = ? "
            "AND id IN (SELECT value FROM json_each(?))",
            (bucket, STATUS_VERIFIED, json.dumps(wanted)),
        )
        keys = {int(row[0]): str(row[1]) for row in archived}
        for object_id in wanted:
            key = keys.get(object_id)
            if key is None:
                found = cat.object_by_id(object_id)
                result.not_archived.append(str(object_id) if found is None else found.key)
                continue
            if key in inside:
                result.already += 1
                continue
            if key in underway and object_id not in chosen:
                result.underway += 1
                continue
            if len(inside) >= MAX_FILES:
                result.left_out += 1
                continue
            found = cat.object_by_id(object_id)
            assert found is not None  # noqa: S101 - it was just read
            inside.add(key)
            result.added += 1
            rows.append(
                (
                    "INSERT INTO items (basket_id, key, collection, rel_path, size, sha256, "
                    "state, added_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        basket.id,
                        found.key,
                        *found.place,
                        found.size,
                        found.sha256,
                        IN_BASKET,
                        now,
                    ),
                )
            )
        self._write(rows)
        return result

    def add_keys(
        self, cat: Catalog, bucket: str, keys: Iterable[str], clock: Clock = _utc_now
    ) -> Added:
        """Add archived files by key."""
        ids: list[int] = []
        missing: list[str] = []
        for key in keys:
            found = cat.object_by_key(key, bucket)
            if found is None or found.status != STATUS_VERIFIED:
                missing.append(key)
            else:
                ids.append(found.id)
        result = self.add(cat, bucket, ids, clock)
        result.not_archived = missing + result.not_archived
        return result

    def remove(self, bucket: str, keys: Iterable[str]) -> int:
        """Take files out of the open basket; the number taken out."""
        basket_id = self.open_id(bucket)
        if basket_id is None:
            return 0
        wanted = set(keys)
        before = self._rows("SELECT key FROM items WHERE basket_id = ?", (basket_id,))
        taken = [str(row[0]) for row in before if row[0] in wanted]
        self._write(
            [
                ("DELETE FROM items WHERE basket_id = ? AND key = ?", (basket_id, key))
                for key in taken
            ]
        )
        return len(taken)

    def tidy(self, cat: Catalog, bucket: str) -> int:
        """Take the files out of the open basket that left the archive since they were added: the
        number taken out."""
        basket_id = self.open_id(bucket)
        known = (
            "SELECT 1 FROM batches WHERE bucket = ? UNION SELECT 1 FROM objects WHERE bucket = ?"
        )
        if basket_id is None or not cat.query(known, (bucket, bucket)):
            return 0  # a lost catalog says nothing about the archive
        rows = self._rows("SELECT key FROM items WHERE basket_id = ?", (basket_id,))
        keys = [str(row[0]) for row in rows]
        there = still_archived(cat, bucket, keys)
        return self.remove(bucket, set(keys) - there) if len(there) < len(keys) else 0

    def clear(self, bucket: str) -> int:
        """Empty the open basket; the number of files taken out."""
        basket_id = self.open_id(bucket)
        if basket_id is None:
            return 0
        count = int(
            self._rows("SELECT count(*) FROM items WHERE basket_id = ?", (basket_id,))[0][0]
        )
        self._write([("DELETE FROM items WHERE basket_id = ?", (basket_id,))])
        return count

    # Requests and status

    def _mark_requested(
        self,
        basket: Basket,
        tier: str,
        days: int,
        now: datetime,
        later: Iterable[str] = (),
        next_id: str | None = None,
    ) -> None:
        """Mark a basket requested; move the ``later`` keys to a new open basket ``next_id``."""
        hours = cost.TIER_HOURS[tier]
        statements: list[tuple[str, Iterable[object]]] = [
            (
                "UPDATE baskets SET requested_at = ?, tier = ?, days = ?, ready_by = ? "
                "WHERE id = ?",
                (_text(now), tier, days, _text(now + timedelta(hours=hours)), basket.id),
            )
        ]
        moved = list(later)
        if moved and next_id is not None:
            statements.append(
                (
                    "INSERT INTO baskets (id, bucket, created_at) VALUES (?, ?, ?)",
                    (next_id, basket.bucket, _text(now)),
                )
            )
            statements.extend(
                (
                    "UPDATE items SET basket_id = ? WHERE basket_id = ? AND key = ?",
                    (next_id, basket.id, key),
                )
                for key in moved
            )
        self._write(statements)

    def _new_id(self, basket: Basket, new_id: str) -> Basket:
        """Give an open basket and its files a new id; returns the basket under it."""
        try:
            with self._db:
                # The items point at the basket's id: check that only once both are changed.
                self._db.execute("BEGIN")
                self._db.execute("PRAGMA defer_foreign_keys = ON")
                self._db.execute(
                    "UPDATE baskets SET id = ? WHERE id = ? AND requested_at IS NULL",
                    (new_id, basket.id),
                )
                self._db.execute(
                    "UPDATE items SET basket_id = ? WHERE basket_id = ?", (new_id, basket.id)
                )
        except sqlite3.Error as error:
            raise StoreError(f"The restore file cannot be written: {error}.") from None
        return _with(basket, id=new_id)

    def _record(self, basket_id: str, results: list[tuple[str, Answer]]) -> None:
        self._write(
            [
                (
                    "UPDATE items SET state = ?, requested_at = coalesce(?, requested_at), "
                    "ready_at = coalesce(?, ready_at), expires_at = ?, error = ? "
                    "WHERE basket_id = ? AND key = ?",
                    (
                        answer.state,
                        answer.requested_at,
                        answer.ready_at,
                        answer.expires_at,
                        answer.error,
                        basket_id,
                        key,
                    ),
                )
                for key, answer in results
            ]
        )

    def _checked(self, basket_id: str, now: datetime) -> None:
        self._write([("UPDATE baskets SET checked_at = ? WHERE id = ?", (_text(now), basket_id))])

    # Downloads and the free allowance

    def downloads(self, basket_id: str) -> dict[str, Download]:
        """Each recorded download of a basket, by key."""
        rows = self._rows(
            "SELECT key, path, state, started_at, finished_at, error, earlier, file_id "
            "FROM downloads "
            "WHERE basket_id = ?",
            (basket_id,),
        )
        return {
            str(row[0]): Download(
                key=row[0],
                path=row[1],
                state=row[2],
                started_at=row[3],
                finished_at=row[4],
                error=row[5],
                earlier=tuple(line for line in (row[6] or "").split("\n") if line),
                file_id=row[7],
            )
            for row in rows
        }

    def _download_started(
        self,
        basket_id: str,
        key: str,
        path: str,
        now: datetime,
        earlier: Iterable[str] = (),
        file_id: str | None = None,
    ) -> None:
        self._write(
            [
                (
                    "INSERT INTO downloads (basket_id, key, path, state, started_at, earlier, "
                    "file_id) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (basket_id, key) "
                    "DO UPDATE SET path = excluded.path, state = excluded.state, "
                    "started_at = excluded.started_at, finished_at = NULL, error = NULL, "
                    "earlier = excluded.earlier, file_id = excluded.file_id",
                    (
                        basket_id,
                        key,
                        path,
                        DOWNLOADING,
                        _text(now),
                        "\n".join(earlier) or None,
                        file_id,
                    ),
                )
            ]
        )

    def _download_ended(
        self, basket_id: str, key: str, state: str, now: datetime, error: str | None = None
    ) -> None:
        self._write(
            [
                (
                    "UPDATE downloads SET state = ?, finished_at = ?, error = ? "
                    "WHERE basket_id = ? AND key = ?",
                    (state, _text(now), error, basket_id, key),
                )
            ]
        )

    def fetched(self, month: str) -> int:
        """Bytes IceDepot downloaded from S3 on this computer in ``month`` (``YYYY-MM``)."""
        rows = self._rows("SELECT bytes FROM fetched WHERE month = ?", (month,))
        return int(rows[0][0]) if rows else 0

    def _add_fetched(self, month: str, size: int) -> None:
        if size <= 0:
            return
        self._write(
            [
                (
                    "INSERT INTO fetched (month, bytes) VALUES (?, ?) ON CONFLICT (month) "
                    "DO UPDATE SET bytes = bytes + excluded.bytes",
                    (month, size),
                )
            ]
        )

    def pending_bytes(self, month: str) -> int:
        """Size of files requested in ``month`` that are not downloaded and verified yet."""
        rows = self._rows(
            "SELECT coalesce(sum(i.size), 0) FROM items i "
            "WHERE substr(i.requested_at, 1, 7) = ? AND i.state IN (?, ?) "
            "AND NOT EXISTS (SELECT 1 FROM downloads d WHERE d.basket_id = i.basket_id "
            "AND d.key = i.key AND d.state = ?)",
            (month, REQUESTED, READY, VERIFIED),
        )
        return int(rows[0][0])


def _unique(values: Iterable[int]) -> Iterator[int]:
    seen: set[int] = set()
    for value in values:
        if value not in seen:
            seen.add(value)
            yield value


def _connect(path: Path) -> sqlite3.Connection:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=5.0, check_same_thread=False)
    except (OSError, sqlite3.Error) as error:
        raise StoreError(f"The restore file {path} cannot be opened: {error}.") from None
    return connection


def _migrate(connection: sqlite3.Connection, path: Path | None) -> None:
    try:
        with closing(connection.execute("PRAGMA user_version")) as cursor:
            version = int(cursor.fetchone()[0])
        if version > len(_MIGRATIONS):
            raise RestoreError(
                f"The restore file {path} was made by a newer IceDepot (version {version}). "
                "Update IceDepot to use it."
            )
        for number in range(version, len(_MIGRATIONS)):
            connection.executescript(
                f"BEGIN; {_MIGRATIONS[number]} PRAGMA user_version = {number + 1}; COMMIT;"
            )
        connection.execute("PRAGMA foreign_keys = ON")
    except sqlite3.Error as error:
        connection.close()
        raise StoreError(f"The restore file {path} cannot be used: {error}.") from None


def open_store(folder: Path | None = None) -> Store:
    """Open (and make, the first time) ``restores.sqlite`` in the app data folder."""
    path = store_path(folder)
    connection = _connect(path)
    _migrate(connection, path)
    return Store(connection, path)


def open_in_memory() -> Store:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    _migrate(connection, None)
    return Store(connection, None)


# Filling from a folder, a month or a search


@dataclass(frozen=True)
class FileState:
    """Where the restore of one archived file stands. A file without one is just archived."""

    state: str  # REQUESTED (being restored) or READY
    until: str | None = None  # when the restored copy ends, or by when it should be ready
    basket_id: str = ""


def _ready_by(basket: Basket, item: Item) -> datetime | None:
    """By when S3 should have restored ``item``: a file that S3 refused can be asked for again
    long after the rest of its basket."""
    asked = _moment(item.requested_at or basket.requested_at)
    hours = cost.TIER_HOURS.get(basket.tier or cost.BULK)
    return None if asked is None or hours is None else asked + timedelta(hours=hours)


def file_states(store: Store, bucket: str, now: datetime) -> dict[str, FileState]:
    """The files of ``bucket`` being restored or ready, by key, from the local records only.

    A restored copy past its end is not listed: the file is just archived again. So is one that
    was asked for so long ago that its copy has ended, though nobody looked since. When a file
    is in several requests, a ready copy wins, then the latest end.
    """
    found: dict[str, FileState] = {}
    for basket in store.requested(bucket):
        # S3 keeps a copy to the end of its last day (UTC), hence one day more.
        kept = timedelta(days=(basket.days or 0) + 1)
        for item in basket.items:
            ready_by = _ready_by(basket, item)
            if item.state == READY:
                ends = _moment(item.expires_at)
                if ends is not None and ends <= now:
                    continue
                state = FileState(READY, item.expires_at, basket.id)
            elif item.state == REQUESTED and (ready_by is None or ready_by + kept > now):
                until = None if ready_by is None else _text(ready_by)
                state = FileState(REQUESTED, until, basket.id)
            else:
                continue
            old = found.get(item.key)
            if old is None or (state.state == READY, state.until or "") > (
                old.state == READY,
                old.until or "",
            ):
                found[item.key] = state
    return found


def basket_name(basket: Basket) -> str:
    """What a basket holds, in words: ``4 files from Family photos``, or one file's name."""
    if len(basket.items) == 1:
        return basket.items[0].path.rsplit("/", 1)[-1]
    found = list(dict.fromkeys(item.collection for item in basket.items))
    text = _files(len(basket.items))
    if not found:
        return text
    if len(found) == 1:
        return f"{text} from {found[0]}"
    if len(found) == 2:
        return f"{text} from {found[0]} and {found[1]}"
    return f"{text} from {found[0]} and {len(found) - 1} other folders"


@dataclass(frozen=True)
class Standing:
    """How far a requested basket is: each file is counted once, at its furthest step.

    ``ends`` is when the first restored copy that was not downloaded yet ends, and ``bytes``
    the size of those copies. ``again`` holds the keys that only a new request brings back.
    """

    restoring: int = 0
    ready: int = 0
    downloaded: int = 0
    ended: int = 0
    failed: int = 0
    bytes: int = 0
    ends: str | None = None
    again: tuple[str, ...] = ()

    @property
    def step(self) -> str:
        """The one thing that comes next: ready, restoring, downloaded or ended."""
        if self.ready:
            return "ready"
        if self.restoring:
            return "restoring"
        return "ended" if self.again else "downloaded"


def item_step(item: Item, record: Download | None, now: datetime) -> str:
    """Where one file is: downloaded, ready, restoring, ended or failed."""
    if record is not None and record.state == VERIFIED:
        return "downloaded"
    if item.state == READY:
        ends = _moment(item.expires_at)
        return "ended" if ends is not None and ends <= now else "ready"
    if item.state == EXPIRED:
        return "ended"
    return "failed" if item.state == FAILED else "restoring"


def standing(basket: Basket, records: dict[str, Download], now: datetime) -> Standing:
    """Where the files of a requested basket are, from the local records only."""
    counts = dict.fromkeys(("restoring", "ready", "downloaded", "ended", "failed"), 0)
    size, ends, again = 0, [], []
    for item in basket.items:
        step = item_step(item, records.get(item.key), now)
        counts[step] += 1
        if step == "ready":
            size += item.size
            ends += [item.expires_at] if item.expires_at else []
        elif step in ("ended", "failed"):
            again.append(item.key)
    return Standing(**counts, bytes=size, ends=min(ends, default=None), again=tuple(again))


def folder_ids(cat: Catalog, bucket: str, collection: str, path: str = "") -> list[int]:
    """Ids of the verified files of ``bucket`` under a folder of a collection, subfolders too."""
    rows = cat.query(
        "SELECT id FROM objects WHERE bucket = ? AND status = ? AND place_collection = ? "
        "AND place_path >= ? AND place_path < ? ORDER BY place_path COLLATE NOCASE, id",
        (bucket, STATUS_VERIFIED, collection, *places.below(path.strip("/"))),
    )
    return [int(row[0]) for row in rows]


def month_ids(cat: Catalog, bucket: str, year: int, month: int) -> list[int]:
    """Ids of the verified files of ``bucket`` dated in a month, as the timeline counts them."""
    return browse.month_ids(cat, bucket, year, month)


def search_ids(cat: Catalog, bucket: str, query: search.Query) -> list[int]:
    """Ids of every file a search finds, whatever page the query asked for."""
    return search.all_ids(cat, bucket, query)


# Requests


@dataclass(frozen=True)
class Answer:
    """Where one file's restore stands, as recorded."""

    state: str
    requested_at: str | None = None
    ready_at: str | None = None
    expires_at: str | None = None
    error: str | None = None


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def _reason(error: ClientError | BotoCoreError) -> str:
    if isinstance(error, BotoCoreError):
        return auth.no_answer(error)
    code = _code(error)
    if code in _NOT_FOUND:
        return "the file is not in the bucket"
    if code in ("AccessDenied", "403"):
        return "S3 refused it: the IceDepot role may not do this (AccessDenied)"
    # The code only: S3's own message text stays out of what the pages and commands show.
    return f"S3 refused it ({code or 'no error code'})"


def basket_document(basket: Basket, tier: str, days: int, now: datetime) -> bytes:
    """The basket file: what the email function reads (``basket``, ``keys``) and a record."""
    document = {
        "basket": basket.id,
        "keys": [item.key for item in basket.items],
        "tier": tier,
        "days": days,
        "requested_at": _text(now),
        "files": basket.files,
        "bytes": basket.bytes,
        "layout": LAYOUT,
    }
    return (json.dumps(document, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _put_basket_file(
    s3: Any, bucket: str, basket: Basket, tier: str, days: int, now: datetime
) -> bool:
    """Write ``_restores/<id>.json``; False when it is already there (a request run again)."""
    try:
        s3.put_object(
            Bucket=bucket,
            Key=basket.basket_key,
            Body=basket_document(basket, tier, days, now),
            ContentType="application/json",
            StorageClass="STANDARD",
            IfNoneMatch="*",
        )
    except ClientError as error:
        if _code(error) in _KEY_TAKEN:
            return False
        raise RestoreError(f"The basket file could not be written: {_reason(error)}.") from None
    except BotoCoreError as error:
        raise RestoreError(f"The basket file could not be written: {_reason(error)}.") from None
    return True


def _mark_ready(s3: Any, bucket: str, basket_id: str, key: str) -> bool:
    """Write the email marker of a file S3 will send no event for; False when refused."""
    try:
        s3.put_object(
            Bucket=bucket,
            Key=ready_marker_key(basket_id, key),
            Body=b"",
            StorageClass="STANDARD",
            IfNoneMatch="*",
        )
    except ClientError as error:
        if _code(error) in _KEY_TAKEN:
            return True  # marked already, by a request run before or by the email function
        log.warning("Ready marker of %s in basket %s not written: %s", key, basket_id, error)
        return False
    except BotoCoreError as error:
        log.warning("Ready marker of %s in basket %s not written: %s", key, basket_id, error)
        return False
    return True


def _mark_failed(
    s3: Any, bucket: str, basket_id: str, keys: list[str], pool: ThreadPoolExecutor
) -> int:
    """Mark the files that S3 refused, for the email: it waits for a marker of every file of the
    basket, so one that failed would hold it back for all the others. The first one alone: with
    no answer for it, the others are not tried. The number not marked."""
    if not keys or not _mark_ready(s3, bucket, basket_id, keys[0]):
        return len(keys)
    marked = pool.map(lambda key: _mark_ready(s3, bucket, basket_id, key), keys[1:])
    return sum(not done for done in marked)


def _unmark(s3: Any, bucket: str, basket_id: str, keys: list[str]) -> None:
    """Take the markers of failed files away before they are asked for again: the email waits for
    them now. A marker that stays only means that the email may come too early."""
    _take_away(s3, bucket, [ready_marker_key(basket_id, key) for key in keys])


def _take_away(s3: Any, bucket: str, markers: list[str]) -> None:
    """Remove markers of the restore email, empty objects under ``_restores/``. Never raises."""
    for start in range(0, len(markers), 1000):
        some = [{"Key": key} for key in markers[start : start + 1000]]
        try:
            s3.delete_objects(Bucket=bucket, Delete={"Objects": some, "Quiet": True})
        except (ClientError, BotoCoreError) as error:
            log.warning("Markers of the restore email not taken away: %s", error)
            return


def _restore_one(s3: Any, bucket: str, key: str, tier: str, days: int, now: str) -> Answer:
    try:
        answer = s3.restore_object(
            Bucket=bucket,
            Key=key,
            RestoreRequest={"Days": days, "GlacierJobParameters": {"Tier": tier}},
        )
    except ClientError as error:
        code = _code(error)
        if code == _IN_PROGRESS:
            return Answer(REQUESTED, requested_at=now)
        if code == _NOT_ARCHIVED:
            # Not in an archive storage class: it can be downloaded as it is.
            return Answer(READY, requested_at=now, ready_at=now)
        return Answer(FAILED, error=_reason(error))
    except BotoCoreError as error:
        return Answer(FAILED, error=_reason(error))
    status = int(answer.get("ResponseMetadata", {}).get("HTTPStatusCode", 202))
    if status == 200:
        # Already restored: S3 keeps the copy for the new number of days.
        return Answer(READY, requested_at=now, ready_at=now)
    return Answer(REQUESTED, requested_at=now)


def free_left(store: Store, now: datetime) -> int:
    """The free download allowance left this month, in bytes: the monthly allowance minus what
    IceDepot downloaded on this computer (it cannot see other downloads from the account)."""
    return max(0, cost.free_download_bytes() - store.fetched(month_of(now)))


def free_choice(store: Store, basket: Basket, now: datetime) -> tuple[list[Item], list[Item]]:
    """The files to request now in free-download mode, and those left for later."""
    left = free_left(store, now) - store.pending_bytes(month_of(now))
    now_items: list[Item] = []
    later: list[Item] = []
    total = 0
    for item in basket.items:
        if total + item.size <= left:
            now_items.append(item)
            total += item.size
        else:
            later.append(item)
    if not now_items:
        message = (
            f"Nothing fits in this month's free download allowance: {gigabytes(max(0, left))} "
            "left, counting IceDepot's downloads on this computer and files requested this month "
            f"that are not downloaded yet. Request again from {next_month_start(now)} (UTC), "
            "or without free-download mode to pay the download fee."
        )
        too_big = [item.key for item in basket.items if item.size > cost.free_download_bytes()]
        if too_big:
            message += (
                f" {too_big[0]} is larger than the whole monthly allowance: "
                "request it without free-download mode."
            )
        raise RestoreError(message)
    return now_items, later


def request(
    store: Store,
    s3: Any,
    bucket: str,
    basket_id: str | None = None,
    *,
    tier: str = cost.BULK,
    days: int = cost.DEFAULT_DAYS,
    clock: Clock = _utc_now,
    workers: int = WORKERS,
    free_only: bool = False,
) -> Requested:
    """Request the open basket of ``bucket``, or run a requested basket's request again.

    Writes the basket file first, then sends one RestoreObject per file not requested yet (or
    failed before). Raises RestoreError when there is nothing to request or the basket file
    cannot be written; a file refused by S3 is recorded as failed and the others go on. With
    ``free_only``, an open basket is requested only up to the free download allowance left
    this month; its other files move to a new open basket.
    """
    tier = cost.check_tier(tier)
    days = cost.check_days(days)
    if basket_id is None:
        open_id = store.open_id(bucket)
        if open_id is None:
            raise RestoreError("The restore basket is empty: add files first.")
        basket = store.basket(open_id)
    else:
        basket = store.basket(basket_id)
    if basket is None or basket.bucket != bucket:
        raise RestoreError("No such restore basket in this bucket.")
    if not basket.items:
        raise RestoreError("The restore basket is empty: add files first.")
    if basket.requested_at is not None:
        tier, days = basket.tier or tier, basket.days or days
    now = clock()
    later: list[Item] = []
    if free_only and basket.requested_at is None:
        chosen, later = free_choice(store, basket, now)
        basket = _with(basket, items=chosen)
    written = _put_basket_file(s3, bucket, basket, tier, days, now)
    if not written and basket.requested_at is None:
        # An earlier request of this open basket wrote its file, then stopped before marking
        # it requested here. That file may list other files: give the basket a new id.
        basket = store._new_id(basket, new_basket_id(clock))
        written = _put_basket_file(s3, bucket, basket, tier, days, now)
    next_id = new_basket_id(clock) if later else None
    if basket.requested_at is None:
        store._mark_requested(basket, tier, days, now, [item.key for item in later], next_id)
    todo = [item.key for item in basket.items if item.state in (IN_BASKET, FAILED)]
    _unmark(s3, bucket, basket.id, [item.key for item in basket.items if item.state == FAILED])
    stamp = _text(now)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        answers = list(pool.map(lambda key: _restore_one(s3, bucket, key, tier, days, stamp), todo))
        results = list(zip(todo, answers, strict=True))
        store._record(basket.id, results)
        if basket.requested_at is not None and any(a.state == REQUESTED for a in answers):
            # Files asked for again: the email of the others may be sent already, and there is one
            # for each ``.sent``. Before the markers, which can make the function send it.
            _take_away(s3, bucket, [f"{BASKETS_PREFIX}{basket.id}.sent"])
        ready_keys = [key for key, answer in results if answer.state == READY]
        unmarked = sum(1 for key in ready_keys if not _mark_ready(s3, bucket, basket.id, key))
        failed = [key for key, answer in results if answer.state == FAILED]
        if len(failed) < len(basket.items):  # else there is nothing to wait for
            unmarked += _mark_failed(s3, bucket, basket.id, failed, pool)
    updated = store.basket(basket.id)
    assert updated is not None  # noqa: S101
    return Requested(
        basket=updated,
        requested=sum(1 for answer in answers if answer.state == REQUESTED),
        ready=sum(1 for answer in answers if answer.state == READY),
        failed=sum(1 for answer in answers if answer.state == FAILED),
        basket_file_written=written,
        moved=len(later),
        next_basket=next_id,
        unmarked=unmarked,
    )


# Status


@dataclass(frozen=True)
class RestoreHeader:
    """HeadObject's ``Restore`` header, read."""

    ongoing: bool
    expires_at: datetime | None


def parse_restore_header(value: str | None) -> RestoreHeader | None:
    """None when there is no header (never restored, or the copy expired)."""
    if not value:
        return None
    ongoing = _ONGOING.search(value)
    expiry = _EXPIRY.search(value)
    expires_at = None
    if expiry:
        try:
            expires_at = parsedate_to_datetime(expiry.group(1)).astimezone(UTC)
        except (TypeError, ValueError):
            expires_at = None
    return RestoreHeader(
        ongoing=bool(ongoing and ongoing.group(1).lower() == "true"), expires_at=expires_at
    )


def _check_one(s3: Any, bucket: str, item: Item, now: datetime) -> Answer:
    try:
        head = s3.head_object(Bucket=bucket, Key=item.key)
    except ClientError as error:
        if _code(error) in _NOT_FOUND:
            return Answer(FAILED, error=_reason(error))
        # Any other refusal (an expired sign-in, throttling) says nothing about the file:
        # keep what was recorded, as when S3 is not reached.
        return Answer(
            item.state,
            expires_at=item.expires_at,
            error=f"Not checked: {_reason(error)}",
        )
    except BotoCoreError as error:
        # Not reached this time: keep what was recorded.
        return Answer(
            item.state,
            expires_at=item.expires_at,
            error=f"Not checked: {_reason(error)}",
        )
    storage_class = str(head.get("StorageClass") or "STANDARD")
    header = parse_restore_header(head.get("Restore"))
    stamp = _text(now)
    if header is None:
        if storage_class not in ("DEEP_ARCHIVE", "GLACIER"):
            return Answer(READY, ready_at=stamp)
        if item.state == READY or (item.expires_at and item.expires_at <= stamp):
            return Answer(EXPIRED, expires_at=item.expires_at)
        if item.state == EXPIRED:
            return Answer(EXPIRED, expires_at=item.expires_at)
        return Answer(
            item.state,
            error="S3 shows no restore of this file yet. Request it again if this stays.",
        )
    if header.ongoing:
        return Answer(REQUESTED)
    expires = _text(header.expires_at) if header.expires_at else None
    if header.expires_at is not None and header.expires_at <= now:
        return Answer(EXPIRED, expires_at=expires)
    return Answer(READY, ready_at=stamp, expires_at=expires)


def check(
    store: Store,
    s3: Any,
    basket_id: str,
    *,
    clock: Clock = _utc_now,
    workers: int = WORKERS,
) -> Basket:
    """Ask S3 where each requested file of a basket stands, and record it."""
    basket = store.basket(basket_id)
    if basket is None:
        raise RestoreError(f"No restore basket {basket_id}.")
    if basket.requested_at is None:
        raise RestoreError("This basket was not requested yet: there is nothing to check.")
    now = clock()
    todo = [item for item in basket.items if item.state != IN_BASKET]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        answers = list(pool.map(lambda item: _check_one(s3, basket.bucket, item, now), todo))
    store._record(basket.id, [(item.key, a) for item, a in zip(todo, answers, strict=True)])
    store._checked(basket.id, now)
    updated = store.basket(basket.id)
    assert updated is not None  # noqa: S101
    return updated


def estimate(
    basket: Basket, region: str | None, tier: str, days: int, free_bytes: int | None = None
) -> cost.RestoreEstimate | None:
    """The basket's restore estimate, or None when IceDepot has no rates for the region."""
    return estimate_items(basket.items, region, tier, days, free_bytes)


def estimate_items(
    items: list[Item], region: str | None, tier: str, days: int, free_bytes: int | None = None
) -> cost.RestoreEstimate | None:
    """The restore estimate of some files, or None when IceDepot has no rates for the region.

    ``free_bytes`` is the free download allowance left this month (``free_left``); the whole
    monthly allowance when not given.
    """
    prices = cost.prices_for(region) if region else None
    if prices is None:
        cost.check_tier(tier)
        cost.check_days(days)
        return None
    free_gb = None if free_bytes is None else Decimal(free_bytes) / cost.BYTES_PER_GB
    return cost.restore_estimate(
        len(items), sum(item.size for item in items), prices, tier, days, free_gb
    )
