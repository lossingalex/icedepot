# SPDX-License-Identifier: Apache-2.0
"""Full-text search and filters over the catalog (SPEC 4.3, specs/catalog-search).

Words are matched against the catalog's FTS5 index (catalog version 5): each typed word must
match the start of a word in an object's paths, capture date, type, place or camera. Filters are
plain SQL on objects and their media records. Search is always within one bucket and only
reads the catalog.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from typing import Any

from icedepot.core import media, sizes
from icedepot.core.catalog import STATUS_VERIFIED, STATUSES, Catalog

KINDS = (media.PHOTO, media.VIDEO, media.OTHER)
SORTS = ("newest", "oldest", "path", "largest", "smallest", "best")
DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
MAX_WORDS = 20

# A word as the index splits it: letters and digits; `_`, `-`, `.`, `/` and spaces separate.
_WORD = re.compile(r"[^\W_]+")


class SearchError(ValueError):
    """A search with a wrong value; the message names it."""


@dataclass(frozen=True)
class Query:
    words: str = ""
    kinds: tuple[str, ...] = ()
    date_from: date | None = None
    date_to: date | None = None
    min_size: int | None = None
    max_size: int | None = None
    camera: str | None = None
    folder: str | None = None  # a folder of the archive, with what is below it
    statuses: tuple[str, ...] = (STATUS_VERIFIED,)
    # Only these keys, such as the files being restored. None for no such limit.
    keys: frozenset[str] | None = None
    sort: str = "newest"
    limit: int = DEFAULT_LIMIT
    offset: int = 0

    def check(self) -> None:
        """Raise SearchError for a wrong value, naming it."""
        for kind in self.kinds:
            if kind not in KINDS:
                raise SearchError(f"Unknown type {kind!r}: use {_choices(KINDS)}.")
        for status in self.statuses:
            if status not in STATUSES:
                raise SearchError(f"Unknown status {status!r}: use {_choices(STATUSES)}.")
        if self.sort not in SORTS:
            raise SearchError(f"Unknown sort order {self.sort!r}: use {_choices(SORTS)}.")
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise SearchError(
                f"The last day ({self.date_to}) is before the first day ({self.date_from})."
            )
        for name, size in (("smallest", self.min_size), ("largest", self.max_size)):
            if size is not None and size < 0:
                raise SearchError(f"The {name} size cannot be negative.")
        if (
            self.min_size is not None
            and self.max_size is not None
            and self.max_size < self.min_size
        ):
            raise SearchError("The largest size is smaller than the smallest size.")
        if not 1 <= self.limit <= MAX_LIMIT:
            raise SearchError(f"The number of files must be between 1 and {MAX_LIMIT}.")
        if self.offset < 0:
            raise SearchError("The offset cannot be negative.")


@dataclass(frozen=True)
class Hit:
    """One file found."""

    id: int
    bucket: str
    key: str
    collection: str
    path: str
    name: str
    size: int
    kind: str
    date: str | None
    captured_at: str | None
    camera: str | None
    place: str | None
    status: str
    thumb: str | None


@dataclass(frozen=True)
class Results:
    bucket: str | None
    total: int
    offset: int
    limit: int
    items: list[Hit] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "bucket": self.bucket,
            "total": self.total,
            "offset": self.offset,
            "limit": self.limit,
            "items": [asdict(item) for item in self.items],
        }


@dataclass(frozen=True)
class Outline:
    """How the files of a search spread over types and months, whatever its page."""

    kinds: dict[str, int]  # files of each type, without the search's own type filter
    months: list[tuple[str, int]]  # ("2019-07", files), newest first
    size: int  # bytes of all files found


def _choices(values: tuple[str, ...]) -> str:
    return ", ".join(values)


def match_expression(words: str) -> str | None:
    """The FTS5 query for typed words: every word must match the start of an indexed word.

    Each word is quoted, so no typed text is read as FTS syntax. None when no word is left.
    """
    found = _WORD.findall(words)[:MAX_WORDS]
    if not found:
        return None
    return " ".join(f'"{word}"*' for word in found)


def parse_size(text: str) -> int:
    """Bytes from text such as ``2000``, ``500KB``, ``10 MB`` or ``1.5GB`` (1 KB = 1,000 bytes)."""
    try:
        return sizes.parse(text)
    except sizes.SizeError as error:
        raise SearchError(str(error)) from None


def parse_day(text: str) -> date:
    """A day written YYYY-MM-DD."""
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise SearchError(f"{text!r} is not a day: write it as YYYY-MM-DD.") from None


def make_query(
    *,
    words: str = "",
    kinds: list[str] | tuple[str, ...] = (),
    date_from: str | None = None,
    date_to: str | None = None,
    min_size: str | None = None,
    max_size: str | None = None,
    camera: str | None = None,
    folder: str | None = None,
    statuses: list[str] | tuple[str, ...] = (),
    sort: str | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> Query:
    """A checked Query from values typed on the command line or sent by the page."""
    query = Query(
        words=words.strip(),
        kinds=tuple(dict.fromkeys(kind.strip().lower() for kind in kinds)),
        date_from=parse_day(date_from) if date_from else None,
        date_to=parse_day(date_to) if date_to else None,
        min_size=parse_size(min_size) if min_size else None,
        max_size=parse_size(max_size) if max_size else None,
        camera=camera.strip() or None if camera else None,
        folder=folder.strip("/") or None if folder else None,
        statuses=tuple(dict.fromkeys(s.strip().lower() for s in statuses)) or (STATUS_VERIFIED,),
        sort=(sort or "newest").strip().lower(),
        limit=DEFAULT_LIMIT if limit is None else limit,
        offset=offset or 0,
    )
    query.check()
    return query


def _like(text: str) -> str:
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _ends_with_any(extensions: frozenset[str]) -> str:
    return " OR ".join(f"o.rel_path LIKE '%{ext}'" for ext in sorted(extensions))


# The type of an object: its media record's, or by extension (as thumbnails decide) when it
# has none. LIKE ignores the case of ASCII letters, as ``media.kind_of`` does.
KIND_SQL = (
    f"coalesce(m.kind, CASE WHEN {_ends_with_any(media.PHOTO_EXTENSIONS)} THEN '{media.PHOTO}' "
    f"WHEN {_ends_with_any(media.VIDEO_EXTENSIONS)} THEN '{media.VIDEO}' "
    f"ELSE '{media.OTHER}' END)"
)
# When it was taken: the capture date, or the modified time (local time) with no media record.
WHEN_SQL = (
    "coalesce(m.captured_at, "
    "strftime('%Y-%m-%dT%H:%M:%S', o.mtime_ns / 1000000000, 'unixepoch', 'localtime'))"
)
DAY_SQL = f"substr({WHEN_SQL}, 1, 10)"

_ORDER = {
    "newest": f"{WHEN_SQL} DESC, o.id DESC",
    "oldest": f"{WHEN_SQL} ASC, o.id ASC",
    "path": "o.place_collection, o.place_path COLLATE NOCASE, o.id",
    "largest": "o.size DESC, o.id",
    "smallest": "o.size ASC, o.id",
    "best": "s.rank, o.id",
}


def _source(bucket: str, query: Query) -> tuple[str, list[object], bool]:
    """FROM and WHERE of a search, their values, and whether words are matched."""
    where = ["o.bucket = ?"]
    match = match_expression(query.words)
    if match is None:
        tables = "objects o"
        params: list[object] = [bucket]
    else:
        # The index finds the matching objects first; CROSS JOIN keeps that order of lookups,
        # so SQLite never checks the match object by object.
        tables = (
            "(SELECT rowid AS id, rank FROM search WHERE search MATCH ?) s "
            "CROSS JOIN objects o ON o.id = s.id"
        )
        params = [match, bucket]
    where.append(f"o.status IN ({', '.join('?' for _ in query.statuses)})")
    params.extend(query.statuses)
    if query.kinds:
        where.append(f"{KIND_SQL} IN ({', '.join('?' for _ in query.kinds)})")
        params.extend(query.kinds)
    if query.date_from:
        where.append(f"{DAY_SQL} >= ?")
        params.append(query.date_from.isoformat())
    if query.date_to:
        where.append(f"{DAY_SQL} <= ?")
        params.append(query.date_to.isoformat())
    if query.min_size is not None:
        where.append("o.size >= ?")
        params.append(query.min_size)
    if query.max_size is not None:
        where.append("o.size <= ?")
        params.append(query.max_size)
    if query.camera:
        where.append("m.camera LIKE ? ESCAPE '\\'")
        params.append(_like(query.camera))
    if query.folder:
        collection, _, path = query.folder.partition("/")
        where.append("o.place_collection = ?")
        params.append(collection)
        if path:
            where.append("substr(o.place_path, 1, ?) = ?")
            params += [len(path) + 1, f"{path}/"]
    if query.keys is not None:
        where.append("o.key IN (SELECT value FROM json_each(?))")
        params.append(json.dumps(sorted(query.keys)))
    source = f"FROM {tables} LEFT JOIN media m ON m.object_id = o.id WHERE {' AND '.join(where)}"
    return source, params, match is not None


def outline(cat: Catalog, bucket: str | None, query: Query) -> Outline:
    """The types and months of all files that match ``query``. Its page is not looked at."""
    query.check()
    kinds = dict.fromkeys(KINDS, 0)
    months: dict[str, int] = {}
    size = 0
    if bucket is not None:
        source, params, _ = _source(bucket, replace(query, kinds=()))
        for kind, month, files, total in cat.query(
            f"SELECT {KIND_SQL}, substr({WHEN_SQL}, 1, 7), count(*), sum(o.size) {source} "
            "GROUP BY 1, 2",
            params,
        ):
            kinds[kind] += int(files)
            if not query.kinds or kind in query.kinds:
                months[month or ""] = months.get(month or "", 0) + int(files)
                size += int(total)
    return Outline(kinds, sorted(months.items(), reverse=True), size)


def all_ids(cat: Catalog, bucket: str, query: Query) -> list[int]:
    """The id of every file that matches ``query``, whatever its page and its limit."""
    query.check()
    source, params, matched = _source(bucket, query)
    order = _ORDER[_sort(query, matched)]
    return [int(row[0]) for row in cat.query(f"SELECT o.id {source} ORDER BY {order}", params)]


def _sort(query: Query, matched: bool) -> str:
    return query.sort if matched or query.sort != "best" else "newest"


def search(cat: Catalog, bucket: str | None, query: Query) -> Results:
    """The files of ``bucket`` that match ``query``, and how many match in all.

    With no bucket, nothing is found (as for every catalog lookup).
    """
    query.check()
    if bucket is None:
        return Results(bucket=None, total=0, offset=query.offset, limit=query.limit)
    source, params, matched = _source(bucket, query)
    sort = _sort(query, matched)
    total = int(cat.query(f"SELECT count(*) {source}", params)[0][0])
    # The page's ids first, sorted with nothing else computed; then their details.
    ids = [
        int(row[0])
        for row in cat.query(
            f"SELECT o.id {source} ORDER BY {_ORDER[sort]} LIMIT ? OFFSET ?",
            [*params, query.limit, query.offset],
        )
    ]
    found = {
        int(row[0]): row
        for row in cat.query(
            "SELECT o.id, o.bucket, o.key, o.place_collection, o.place_path, o.size, "  # noqa: S608
            f"{KIND_SQL}, {DAY_SQL}, m.captured_at, m.camera, m.place, o.status, "
            f"(SELECT t.key FROM thumbs t WHERE t.object_id = o.id AND t.variant = '{media.GRID}') "
            "FROM objects o LEFT JOIN media m ON m.object_id = o.id "
            f"WHERE o.id IN ({', '.join('?' for _ in ids)})",
            ids,
        )
    }
    rows = [found[object_id] for object_id in ids]
    items = [
        Hit(
            id=row[0],
            bucket=row[1],
            key=row[2],
            collection=row[3],
            path=row[4],
            name=row[4].rsplit("/", 1)[-1],
            size=row[5],
            kind=row[6],
            date=row[7],
            captured_at=row[8],
            camera=row[9],
            place=row[10],
            status=row[11],
            thumb=row[12],
        )
        for row in rows
    ]
    return Results(bucket=bucket, total=total, offset=query.offset, limit=query.limit, items=items)
