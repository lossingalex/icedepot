# SPDX-License-Identifier: Apache-2.0
"""Move files and folders in the Folders page (specs/move-files).

A move is sorting only. It changes where IceDepot shows a file, and where a restore saves it.
The object in the bucket is not touched: it keeps its key and its storage class, and the
catalog keeps the path the file was archived from, which is what "already archived" and "safe
to delete" look at. No local file is touched either.

Each move writes one small record under ``_moves/`` before the catalog changes, never replaced,
naming the files and their new place. A rebuilt catalog, or a merge with another computer,
reads the records in the order S3 received them, so the sorting is never only on one computer.
No archive lock is needed for that, so files can be moved while an upload runs.
"""

from __future__ import annotations

import enum
import gzip
import itertools
import json
import re
import secrets
import time
import unicodedata
import zlib
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from io import BytesIO
from pathlib import PurePosixPath
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from icedepot.core import catalog, live_photos, marker, places, storage
from icedepot.core.catalog import STATUS_VERIFIED, Catalog
from icedepot.core.deletions import reason

PREFIX = "_moves/"
KIND = "icedepot-move"
VERSION = 1
CONTENT_TYPE = "application/x-ndjson"
MAX_RECORD_BYTES = 512 * 1024 * 1024  # once unzipped: about two million files
READERS = 8  # records read at the same time
WRITE_TRIES = 3  # an upload can hold the catalog for a moment
WRITE_ROWS = 10_000  # files written in one step: under a second, so an upload never waits long

_RECORD = re.compile(r"^_moves/\d{8}T\d{12}Z-[0-9a-f]{6}\.jsonl\.gz$")
_INVISIBLE = frozenset({"Cc", "Cf", "Zl", "Zp"})

Clock = Callable[[], datetime]
Place = tuple[str, str]  # a collection and the path in it; an empty path is the collection

TOP: Place = ("", "")  # above the collections: only folders can be there


class Why(enum.Enum):
    """Why files were not moved, in words that name no file: the pages show only these."""

    NOTHING = "Choose the files or folders to move."
    THERE_ALREADY = "There is nothing to move: every file is there already."
    NOT_CHOSEN = "Choose the folder to move to."
    NO_FOLDER = "Choose a folder: a file cannot be outside every folder."
    INTO_ITSELF = "A folder cannot be moved into itself. Choose a folder outside it."
    BAD_NAME = (
        "This cannot be the name of a folder. A name cannot be only dots, and cannot hold a "
        "backslash, a line break or an invisible character."
    )
    A_FILE = "A file in that folder already has the name of the folder."
    TOO_LONG = "The path would be too long there. Choose a folder that is not so deep."
    GONE = "No archived file is in that folder."
    CHANGED = (
        "The archive changed since these files were chosen. Nothing was moved. Choose them again."
    )
    NOT_RECORDED = "The record of the move could not be written in the bucket. Nothing was moved."
    NOT_IN_CATALOG = (
        "The move is recorded in the bucket, but the catalog on this computer could not be "
        "changed. `icedepot rebuild-catalog` shows the files in their new place."
    )


class MoveError(Exception):
    """The move was not done. ``why`` says it in general, ``detail`` names what is wrong."""

    def __init__(self, why: Why, detail: str = "") -> None:
        super().__init__(f"{why.value} ({detail})" if detail else why.value)
        self.why = why


@dataclass(frozen=True)
class Moved:
    """One file and the places it is shown at, before and after."""

    key: str
    size: int
    source: Place
    target: Place

    @property
    def renamed(self) -> bool:
        """Whether its name got a number because the name was taken."""
        return _name(self.source[1]) != _name(self.target[1])


@dataclass(frozen=True)
class MovePlan:
    bucket: str
    files: tuple[Moved, ...]
    already: int = 0  # files that are there already

    @property
    def size(self) -> int:
        return sum(one.size for one in self.files)

    @property
    def renamed(self) -> list[Moved]:
        return [one for one in self.files if one.renamed]

    def back(self) -> MovePlan:
        """The move that undoes this one."""
        return MovePlan(
            self.bucket,
            tuple(replace(one, source=one.target, target=one.source) for one in self.files),
        )


@dataclass
class Records:
    """What the bucket's move records say: the last place of each file, and when S3 got it."""

    places: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # records that cannot be read


def _name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _same(text: str) -> str:
    """Names that are one name on a Mac or on Windows give the same text."""
    return unicodedata.normalize("NFC", text).casefold()


def _under(folder: Place, name: str) -> Place:
    """The place called ``name`` in ``folder``."""
    collection, path = folder
    if not collection:
        return name, ""
    return collection, f"{path}/{name}" if path else name


def parse(text: str) -> Place:
    """A place from its text, ``collection/folder/name``. Empty for the top."""
    collection, _, path = "/".join(part for part in text.split("/") if part).partition("/")
    return collection, path


# Choosing the target


def _names_in(cat: Catalog, bucket: str, folder: Place) -> list[str]:
    """The names of the folders directly in ``folder``."""
    collection, path = folder
    if not collection:
        rows = cat.query(
            "SELECT DISTINCT place_collection FROM objects WHERE bucket = ? AND status = ?",
            (bucket, STATUS_VERIFIED),
        )
        return sorted(str(row[0]) for row in rows)
    prefix = f"{path}/" if path else ""
    rows = cat.query(
        "SELECT DISTINCT substr(rest, 1, instr(rest, '/') - 1) FROM ("
        "SELECT substr(place_path, ?) AS rest FROM objects WHERE bucket = ? AND status = ? "
        "AND place_collection = ? AND substr(place_path, 1, ?) = ?) WHERE instr(rest, '/') > 0",
        (len(prefix) + 1, bucket, STATUS_VERIFIED, collection, len(prefix), prefix),
    )
    return sorted(str(row[0]) for row in rows)


def _known_name(names: list[str], name: str) -> str | None:
    """The folder of ``names`` called ``name``, whatever the case: on most computers two
    folders cannot differ by case only."""
    if name in names:
        return name
    return next((one for one in names if _same(one) == _same(name)), None)


def _new_name(name: str) -> str:
    """The name of a folder that does not exist yet. Raises MoveError when it cannot be one."""
    name = unicodedata.normalize("NFC", name.strip())
    if name in ("", ".", ".."):
        raise MoveError(Why.BAD_NAME, repr(name))
    if "\\" in name or any(unicodedata.category(char) in _INVISIBLE for char in name):
        raise MoveError(Why.BAD_NAME, repr(name))
    return name


def folder(cat: Catalog, bucket: str, inside: Place, new: str = "") -> Place:
    """The folder named by ``new`` in ``inside``, or ``inside`` with no ``new``.

    ``new`` can be a path. A folder that is there already is used as it is written there.
    Raises MoveError when a name cannot be used.
    """
    found = TOP
    for part in [name for name in places.join(*inside).split("/") if name]:
        found = _under(found, _known_name(_names_in(cat, bucket, found), part) or _new_name(part))
    for part in [name for name in new.split("/") if name.strip()]:
        names = _names_in(cat, bucket, found)
        known = part if part in names else _known_name(names, part.strip())
        found = _under(found, known or _new_name(part))
    return found


# Planning


@dataclass(frozen=True)
class _File:
    key: str
    size: int
    shown: Place
    archived: Place


_ROW = "o.key, o.size, o.place_collection, o.place_path, o.collection, o.rel_path"


def _files(rows: Iterable[tuple[Any, ...]]) -> list[_File]:
    return [_File(row[0], int(row[1]), (row[2], row[3]), (row[4], row[5])) for row in rows]


def _in_folder(cat: Catalog, bucket: str, folder: Place) -> list[_File]:
    collection, path = folder
    prefix = f"{path}/" if path else ""
    rows = cat.query(
        f"SELECT {_ROW} FROM objects o WHERE o.bucket = ? AND o.status = ? "  # noqa: S608
        "AND o.place_collection = ? AND substr(o.place_path, 1, ?) = ? ORDER BY o.place_path, o.id",
        (bucket, STATUS_VERIFIED, collection, len(prefix), prefix),
    )
    if not rows:
        raise MoveError(Why.GONE, places.join(*folder))
    return _files(rows)


def _chosen(cat: Catalog, bucket: str, keys: Iterable[str]) -> list[_File]:
    """The files of ``keys``, each with the other part of its Live Photo."""
    ids = []
    for key in keys:
        found = cat.object_by_key(key, bucket)
        if found is None or found.status != STATUS_VERIFIED:
            raise MoveError(Why.CHANGED, key)
        ids.append(found.id)
    ids = live_photos.with_partners(cat, ids)
    if not ids:
        return []
    marks = ", ".join("?" for _ in ids)
    return _files(
        cat.query(
            f"SELECT {_ROW} FROM objects o WHERE o.id IN ({marks}) ORDER BY o.place_path, o.id",  # noqa: S608
            ids,
        )
    )


def _check_target(source: Place, target: Place) -> None:
    if target[0] == source[0] and f"{target[1]}/".startswith(f"{source[1]}/" if source[1] else ""):
        raise MoveError(Why.INTO_ITSELF, places.join(*source))


def plan(
    cat: Catalog,
    bucket: str,
    target: Place,
    *,
    keys: Iterable[str] = (),
    folders: Iterable[Place] = (),
) -> MovePlan:
    """What moving these files and folders into ``target`` does. Raises MoveError.

    A folder moves with everything in it, and joins a folder of the same name in ``target``.
    A file whose name is taken there gets a number, as in ``IMG_1 (2).jpg``, and so do the
    files next to it with the same name before the extension.
    """
    wanted: dict[str, tuple[_File, Place]] = {}
    for source in folders:
        if source == TOP:
            raise MoveError(Why.NOTHING)
        found = _in_folder(cat, bucket, source)
        name = _name(source[1]) if source[1] else source[0]
        parent = parse(places.join(*source).rpartition("/")[0])
        if target == parent:
            root = source
        else:
            _check_target(source, target)
            root = _under(target, _known_name(_names_in(cat, bucket, target), name) or name)
        for one in found:
            rest = one.shown[1][len(source[1]) + 1 :] if source[1] else one.shown[1]
            wanted.setdefault(one.key, (one, _under(root, rest)))
    chosen = _chosen(cat, bucket, keys)
    if chosen and target == TOP:
        raise MoveError(Why.NO_FOLDER)
    for one in chosen:
        wanted.setdefault(one.key, (one, _under(target, _name(one.shown[1]))))
    if not wanted:
        raise MoveError(Why.NOTHING)
    moving = [pair for pair in wanted.values() if pair[0].shown != pair[1]]
    return MovePlan(
        bucket, tuple(_numbered(cat, bucket, moving)), already=len(wanted) - len(moving)
    )


def plan_back(
    cat: Catalog, bucket: str, *, keys: Iterable[str] = (), folders: Iterable[Place] = ()
) -> MovePlan:
    """What showing these files where they were archived from does. Raises MoveError."""
    found: dict[str, _File] = {}
    for source in folders:
        found.update((one.key, one) for one in _in_folder(cat, bucket, source))
    found.update((one.key, one) for one in _chosen(cat, bucket, keys))
    moved = [
        Moved(one.key, one.size, one.shown, one.archived)
        for one in found.values()
        if one.shown != one.archived
    ]
    return MovePlan(bucket, tuple(moved), already=len(found) - len(moved))


def _above(place: Place) -> Iterator[str]:
    """Every folder a place is in, as text."""
    folder = places.join(*place).rpartition("/")[0]
    while folder:
        yield folder
        folder = folder.rpartition("/")[0]


def _numbered(cat: Catalog, bucket: str, wanted: list[tuple[_File, Place]]) -> Iterator[Moved]:
    """The moves, with a number on the names that are taken. Raises MoveError."""
    moving = {one.key for one, _ in wanted}
    files: set[str] = set()
    folders: set[str] = set()
    for collection in {target[0] for _, target in wanted}:
        for key, path in cat.query(
            "SELECT key, place_path FROM objects "
            "WHERE bucket = ? AND status = ? AND place_collection = ?",
            (bucket, STATUS_VERIFIED, collection),
        ):
            if key not in moving:
                files.add(_same(places.join(collection, path)))
                folders.update(_same(above) for above in _above((collection, path)))
    for above in dict.fromkeys(above for _, target in wanted for above in _above(target)):
        if _same(above) in files:
            raise MoveError(Why.A_FILE, above)
        folders.add(_same(above))
    taken = files | folders
    # Files with the same name before the extension stay together: a photo, its video, its raw.
    groups: dict[tuple[str, int], list[tuple[_File, Place]]] = {}
    copies: dict[str, int] = {}
    for one, target in wanted:
        whole = places.join(*target)
        copy = copies[_same(whole)] = copies.get(_same(whole), 0) + 1
        stem = whole[: len(whole) - len(PurePosixPath(_name(whole)).suffix)]
        groups.setdefault((_same(stem), copy), []).append((one, target))
    for group in groups.values():
        number = 1
        names = [target for _, target in group]
        while any(_same(places.join(*target)) in taken for target in names):
            number += 1
            names = [_with_number(target, number) for _, target in group]
        taken.update(_same(places.join(*target)) for target in names)
        for (one, _), target in zip(group, names, strict=True):
            if not places.is_place(*target):
                raise MoveError(Why.TOO_LONG, _name(one.shown[1]))
            yield Moved(one.key, one.size, one.shown, target)


def _with_number(place: Place, number: int) -> Place:
    collection, path = place
    suffix = PurePosixPath(_name(path)).suffix
    stem = path[: len(path) - len(suffix)]
    return collection, f"{stem} ({number}){suffix}"


# Moving


def record_body(moves: MovePlan, moment: datetime, device: str) -> bytes:
    """One JSON line that says what this is, then one line per file, compressed with gzip."""
    lines: list[dict[str, object]] = [
        {
            "kind": KIND,
            "version": VERSION,
            "moved_at": moment.isoformat(timespec="seconds"),
            "device": device,
        }
    ]
    lines += [
        {"key": one.key, "collection": one.target[0], "rel_path": one.target[1]}
        for one in moves.files
    ]
    return storage.gzip_bytes("".join(f"{json.dumps(line)}\n" for line in lines).encode("ascii"))


def _write_record(s3: Any, moves: MovePlan, moment: datetime, device: str) -> str:
    key = f"{PREFIX}{moment:%Y%m%dT%H%M%S%f}Z-{secrets.token_hex(3)}.jsonl.gz"
    body = record_body(moves, moment, device)
    try:
        s3.put_object(
            Bucket=moves.bucket,
            Key=key,
            Body=body,
            StorageClass=storage.STANDARD,
            ContentType=CONTENT_TYPE,
            ChecksumCRC64NVME=storage.crc64nvme_b64(storage.crc64nvme(body)),
            IfNoneMatch="*",
        )
    except (ClientError, BotoCoreError) as error:
        raise MoveError(Why.NOT_RECORDED, reason(error)) from None
    return key


def run(
    moves: MovePlan,
    *,
    s3: Any,
    open_catalog: Callable[[], Catalog] = catalog.open_catalog,
    device: str | None = None,
    clock: Clock = lambda: datetime.now(UTC),
) -> str:
    """Write the record, then change the catalog. Returns the record's key.

    Raises MoveError with nothing changed when a file is no longer where the plan saw it, or
    when the record cannot be written. The catalog snapshot in the bucket is left to the next
    sync, which sees that this catalog changed.
    """
    if not moves.files:
        raise MoveError(Why.THERE_ALREADY)
    with open_catalog() as cat:
        shown = {
            str(row[0]): (str(row[1]), str(row[2]))
            for row in cat.query(
                "SELECT key, place_collection, place_path FROM objects "
                "WHERE bucket = ? AND status = ?",
                (moves.bucket, STATUS_VERIFIED),
            )
        }
        if any(shown.get(one.key) != one.source for one in moves.files):
            raise MoveError(Why.CHANGED)
        record = _write_record(s3, moves, clock().astimezone(UTC), device or marker.device_name())
        found = [(one.key, *one.target) for one in moves.files]
        for start in range(0, len(found), WRITE_ROWS):
            _set_places(cat, moves.bucket, found[start : start + WRITE_ROWS])
    return record


def _set_places(cat: Catalog, bucket: str, found: list[tuple[str, str, str]]) -> None:
    for attempt in range(1, WRITE_TRIES + 1):
        try:
            cat.set_places(bucket, found)
            return
        except catalog.CatalogError as error:
            if attempt == WRITE_TRIES or not isinstance(error, catalog.CatalogBusy):
                raise MoveError(Why.NOT_IN_CATALOG, str(error)) from None
            time.sleep(attempt)


# Reading the records


def _places(body: bytes) -> dict[str, Place]:
    """The files of one record. Raises ValueError when it is not one."""
    found: dict[str, Place] = {}
    read = 0
    with gzip.GzipFile(fileobj=BytesIO(body)) as lines:
        for number in itertools.count():
            line = lines.readline(MAX_RECORD_BYTES - read + 1)
            read += len(line)
            if read > MAX_RECORD_BYTES:
                raise ValueError("too large")
            if not line:
                break
            entry = json.loads(line)
            if not isinstance(entry, dict):
                raise ValueError("a line that is not an object")
            if number == 0:
                if entry.get("kind") != KIND:
                    raise ValueError("not a move record")
                if entry.get("version") != VERSION:
                    raise ValueError("made by a newer IceDepot")
                continue
            key, collection, path = (entry.get(n) for n in ("key", "collection", "rel_path"))
            if not isinstance(key, str) or not places.is_place(collection, path):
                raise ValueError("a file with no usable place")
            found[key] = (str(collection), str(path))
    return found


def read(s3: Any, bucket: str) -> Records:
    """The last place of every moved file, from the bucket's records, and their problems."""
    records = Records()
    try:
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=PREFIX)
        listed = [
            (item["LastModified"].astimezone(UTC).isoformat(timespec="seconds"), str(item["Key"]))
            for page in pages
            for item in page.get("Contents", [])
        ]
    except (ClientError, BotoCoreError) as error:
        records.problems.append(f"{PREFIX}: cannot be listed ({reason(error)})")
        return records

    def one(key: str) -> dict[str, Place] | str:
        if not _RECORD.match(key):
            return "not a move record"
        try:
            return _places(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
        except (ClientError, BotoCoreError) as error:
            return f"cannot be read ({reason(error)})"
        except (OSError, EOFError, zlib.error, ValueError, RecursionError) as error:
            return f"not a valid move record ({error})"

    # The time S3 received a record orders the moves of all computers, whatever their clocks
    # say. Within one second the names decide: they start with the computer's own time.
    listed.sort()
    with ThreadPoolExecutor(READERS) as pool:
        for (received, key), found in zip(
            listed, pool.map(one, [key for _, key in listed]), strict=True
        ):
            if isinstance(found, str):
                records.problems.append(f"{key}: {found}")
                continue
            for moved, place in found.items():
                records.places[moved] = (*place, received)
    return records
