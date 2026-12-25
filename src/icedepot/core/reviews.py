# SPDX-License-Identifier: Apache-2.0
"""The folders under review, saved on this computer (specs/archive-reviews).

``reviews.sqlite`` in the app data folder keeps each folder the person added to the archive
page, and the SHA-256 of every file read so far. After a restart a review that was cut short
goes on where it stopped, and a finished one is there without reading its files again.

The file belongs to this computer: it holds local paths, it is never sent to the bucket, and
neither a catalog sync nor a rebuild touches it, so no other computer can add or change a
review. It is only a memory of what was read: before anything is uploaded the folder is looked
at again, and each file is hashed once more while it is sent.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from icedepot.core import config, media
from icedepot.core.scanner import HashedFile, ScannedFile

STORE_FILE = "reviews.sqlite"

_MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        folder TEXT NOT NULL,
        names TEXT,
        collection TEXT,
        previews TEXT NOT NULL,
        stopped INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE hashed (
        review_id INTEGER NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
        rel_path TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        sha256 TEXT NOT NULL,
        ctime_ns INTEGER NOT NULL,
        PRIMARY KEY (review_id, rel_path)
    ) WITHOUT ROWID;
    """,
)


class ReviewError(Exception):
    """The saved reviews could not be opened, read or written. The message says why."""


@dataclass(frozen=True)
class Request:
    """What the person asked to archive: a folder, or the files ``names`` in it. ``into`` is the
    folder of the archive they go to, None for the folder's own name; its column is called
    ``collection``, from when that was one name."""

    folder: Path
    into: str | None = None
    names: tuple[str, ...] | None = None
    previews: media.Previews = media.ALL_PREVIEWS


@dataclass(frozen=True)
class Known:
    """A file as it was read: its hash counts as long as the size and the times stay."""

    size: int
    mtime_ns: int
    sha256: str
    ctime_ns: int = 0

    @classmethod
    def of(cls, item: HashedFile) -> Known:
        return cls(item.size, item.mtime_ns, item.sha256, item.ctime_ns)

    def fits(self, item: ScannedFile) -> bool:
        """Whether ``item`` is still the file that was read. A file that is only in the cloud
        now may have another ctime: making it so changes it, and reading it would download it."""
        same = (item.size, item.mtime_ns) == (self.size, self.mtime_ns)
        return same and (item.cloud_only or item.ctime_ns == self.ctime_ns)


def _previews_text(previews: media.Previews) -> str:
    return json.dumps(vars(previews))


def _request(row: tuple[Any, ...]) -> Request:
    folder, names, into, previews = row
    return Request(
        Path(folder),
        into,
        None if names is None else tuple(json.loads(names)),
        media.Previews(**json.loads(previews)),
    )


class Store:
    """The saved reviews. Use ``open_store``; close it when done."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._db = connection

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self._db.close()

    def add(self, request: Request) -> int:
        names = None if request.names is None else json.dumps(request.names)
        values = (str(request.folder), names, request.into, _previews_text(request.previews))
        try:
            with self._db:
                added = self._db.execute(
                    "INSERT INTO reviews (folder, names, collection, previews) VALUES (?, ?, ?, ?)",
                    values,
                )
        except (sqlite3.Error, UnicodeEncodeError) as error:
            raise ReviewError(f"The review cannot be saved: {error}.") from None
        return int(added.lastrowid or 0)

    def reviews(self) -> dict[int, Request]:
        """Every saved review by its number, the oldest first, without the damaged ones."""
        return {number: found for number, _, found in self._rows() if found is not None}

    def _rows(self) -> list[tuple[int, str, Request | None]]:
        """(number, folder, request) of each review; None for one that makes no sense."""
        try:
            rows = self._db.execute(
                "SELECT id, folder, names, collection, previews FROM reviews ORDER BY id"
            ).fetchall()
        except sqlite3.Error as error:
            raise ReviewError(f"The saved reviews cannot be read: {error}.") from None
        found: list[tuple[int, str, Request | None]] = []
        for number, *row in rows:
            try:
                request = _request(tuple(row))
            except (ValueError, TypeError):
                request = None
            found.append((int(number), str(row[0]), request))
        return found

    def drop_damaged(self) -> list[str]:
        """Forget the reviews that make no sense to this IceDepot. Their folders."""
        damaged = [(number, folder) for number, folder, found in self._rows() if found is None]
        for number, _ in damaged:
            self.remove(number)
        return [folder for _, folder in damaged]

    def stopped(self) -> set[int]:
        """The reviews the person stopped: they do not go on by themselves."""
        try:
            rows = self._db.execute("SELECT id FROM reviews WHERE stopped").fetchall()
        except sqlite3.Error as error:
            raise ReviewError(f"The saved reviews cannot be read: {error}.") from None
        return {int(row[0]) for row in rows}

    def set_stopped(self, review_id: int, stopped: bool) -> None:
        try:
            with self._db:
                self._db.execute(
                    "UPDATE reviews SET stopped = ? WHERE id = ?", (stopped, review_id)
                )
        except sqlite3.Error as error:
            raise ReviewError(f"The review cannot be saved: {error}.") from None

    def keep(self, review_id: int, items: Iterable[HashedFile]) -> None:
        """Save the hashes of files just read. Nothing is saved for a review that was removed."""
        try:
            with self._db:
                self._db.executemany(
                    "INSERT OR REPLACE INTO hashed "
                    "SELECT id, ?, ?, ?, ?, ? FROM reviews WHERE id = ?",
                    [
                        (
                            item.file.rel_path,
                            item.size,
                            item.mtime_ns,
                            item.sha256,
                            item.ctime_ns,
                            review_id,
                        )
                        for item in items
                    ],
                )
        except (sqlite3.Error, UnicodeEncodeError) as error:
            raise ReviewError(f"What was read cannot be saved: {error}.") from None

    def known(self, review_id: int) -> dict[str, Known]:
        """The files read so far, by path in the folder."""
        try:
            rows = self._db.execute(
                "SELECT rel_path, size, mtime_ns, sha256, ctime_ns FROM hashed WHERE review_id = ?",
                (review_id,),
            ).fetchall()
        except sqlite3.Error as error:
            raise ReviewError(f"The saved reviews cannot be read: {error}.") from None
        return {str(path): Known(*rest) for path, *rest in rows}

    def remove(self, review_id: int) -> None:
        """Forget a review. The folder itself is not looked at."""
        try:
            with self._db:
                self._db.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
        except sqlite3.Error as error:
            raise ReviewError(f"The review cannot be removed: {error}.") from None


def store_path(folder: Path | None = None) -> Path:
    return (folder or config.data_dir()) / STORE_FILE


def open_store(folder: Path | None = None) -> Store:
    """Open (and make, the first time) ``reviews.sqlite`` in the app data folder."""
    path = store_path(folder)
    connection: sqlite3.Connection | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=5.0)
        with closing(connection.execute("PRAGMA user_version")) as cursor:
            version = int(cursor.fetchone()[0])
        if version > len(_MIGRATIONS):
            raise ReviewError(
                f"The saved reviews in {path} were made by a newer IceDepot. "
                "Update IceDepot to use them."
            )
        for number in range(version, len(_MIGRATIONS)):
            connection.executescript(
                f"BEGIN; {_MIGRATIONS[number]} PRAGMA user_version = {number + 1}; COMMIT;"
            )
        connection.execute("PRAGMA foreign_keys = ON")
    except (OSError, sqlite3.Error) as error:
        if connection is not None:
            connection.close()
        raise ReviewError(f"The saved reviews in {path} cannot be opened: {error}.") from None
    except ReviewError:
        if connection is not None:
            connection.close()
        raise
    return Store(connection)
