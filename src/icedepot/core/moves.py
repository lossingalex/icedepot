# SPDX-License-Identifier: Apache-2.0
"""Move files and folders in the Folders page (specs/move-files).

A move is sorting only. It changes where IceDepot shows a file, and where a restore saves it.
The object in the bucket is not touched: it keeps its key and its storage class, and the
catalog keeps the path the file was archived from, which is what "already archived" and "safe
to delete" look at. No local file is touched either.

Each move writes one small record under ``_moves/`` before the catalog changes, never replaced,
naming the files and their new place. A rebuilt catalog, or a merge with another computer,
reads the records in the order S3 received them, so the sorting is never only on one computer.
The catalog keeps the names of the records it followed. A sync that finds another one in the
bucket follows them all again: the catalog an older IceDepot saves holds no moves at all.
No archive lock is needed for that, so files can be moved while an upload runs.

A folder is shown because of the files in it, or because the user made it: then it stays with no
file in it. The same records say which folders were made and which are gone.
"""

from __future__ import annotations

import enum
import gzip
import itertools
import json
import re
import secrets
import threading
import time
import unicodedata
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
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
DATA_PREFIX = "data/"
KIND = "icedepot-move"
VERSION = 1
WITH_FOLDERS = 2  # a record that names folders: an IceDepot from before them must not follow it
CONTENT_TYPE = "application/x-ndjson"
MAX_RECORD_BYTES = 512 * 1024 * 1024  # once unzipped: about two million files
READERS = 8  # records read at the same time
WRITE_TRIES = 3  # an upload can hold the catalog for a moment
WRITE_ROWS = 10_000  # files written in one step: under a second, so an upload never waits long

_KEY_TAKEN = frozenset({"PreconditionFailed", "412"})
_NOT_THERE = frozenset({"NoSuchKey", "NotFound", "404"})
_ONE_AT_A_TIME = threading.Lock()  # else two moves could reach the bucket in another order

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
    NO_FOLDER = "Choose a folder, or write a new one: a file cannot be outside every folder."
    INTO_ITSELF = "A folder cannot be moved into itself. Choose a folder outside it."
    BAD_NAME = (
        "This cannot be the name of a folder. A name cannot be only dots, and cannot hold a "
        "backslash, a line break or an invisible character."
    )
    A_FILE = "A file in that folder already has the name of the folder."
    TOO_LONG = "The path would be too long there. Choose a folder that is not so deep."
    GONE = "There is no such folder in the archive."
    NO_NAME = "Write a name for the new folder."
    THERE = "There is already a folder with that name."
    NO_FOLDER_CHOSEN = "Choose the empty folder to remove."
    NOT_EMPTY = "There are files in that folder. Only an empty folder can be removed here."
    CHANGED = (
        "The archive changed since these files were chosen. Nothing was moved. Choose them again."
    )
    NOT_RECORDED = "The record of the move could not be written in the bucket. Nothing was moved."
    NOT_CERTAIN = (
        "S3 did not say whether it has the record of the move. Nothing was moved here, but the "
        "next sync can still show the files in their new place."
    )
    NOT_IN_CATALOG = (
        "The move is recorded in the bucket, but the catalog on this computer could not be "
        "changed. The next sync shows the files in their new place."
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
    made: tuple[Place, ...] = ()  # folders that are shown from now on, with files or not
    gone: tuple[Place, ...] = ()  # folders that are only shown from now on if files are in them

    @property
    def size(self) -> int:
        return sum(one.size for one in self.files)

    @property
    def nothing(self) -> bool:
        return not (self.files or self.made or self.gone)

    @property
    def renamed(self) -> list[Moved]:
        return [one for one in self.files if one.renamed]

    def back(self) -> MovePlan:
        """The move that undoes this one."""
        return MovePlan(
            self.bucket,
            tuple(replace(one, source=one.target, target=one.source) for one in self.files),
            made=self.gone,
            gone=self.made,
        )


@dataclass
class Records:
    """What the bucket's move records say: the last place of each file, and when S3 got it."""

    places: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    folders: set[Place] = field(default_factory=set)  # those the user made, and still there
    names: list[str] = field(default_factory=list)  # records read, or found not to be usable
    problems: list[str] = field(default_factory=list)  # records that cannot be read
    incomplete: bool = False  # S3 did not give one of them: it may do so later
    newer: bool = False  # one of them needs a newer IceDepot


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


def _is_in(place: Place, folder: Place) -> bool:
    """Whether ``place`` is ``folder`` or below it."""
    return f"{places.join(*place)}/".startswith(f"{places.join(*folder)}/")


# Choosing the target


def _names_in(cat: Catalog, bucket: str, folder: Place) -> list[str]:
    """The names of the folders directly in ``folder``."""
    collection, path = folder
    depth = 0 if folder == TOP else places.join(*folder).count("/") + 1
    made = {
        places.join(*one).split("/")[depth]
        for one in cat.folders(bucket)
        if one != folder and (folder == TOP or _is_in(one, folder))
    }
    if not collection:
        rows = cat.query(
            "SELECT DISTINCT place_collection FROM objects WHERE bucket = ? AND status = ?",
            (bucket, STATUS_VERIFIED),
        )
        return sorted(made | {str(row[0]) for row in rows})
    prefix = f"{path}/" if path else ""
    rows = cat.query(
        "SELECT DISTINCT substr(rest, 1, instr(rest, '/') - 1) FROM ("
        "SELECT substr(place_path, ?) AS rest FROM objects WHERE bucket = ? AND status = ? "
        "AND place_collection = ? AND substr(place_path, 1, ?) = ?) WHERE instr(rest, '/') > 0",
        (len(prefix) + 1, bucket, STATUS_VERIFIED, collection, len(prefix), prefix),
    )
    return sorted(made | {str(row[0]) for row in rows})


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
    rows = cat.query(
        f"SELECT {_ROW} FROM objects o WHERE o.bucket = ? AND o.status = ? "  # noqa: S608
        "AND o.place_collection = ? AND o.place_path >= ? AND o.place_path < ? "
        "ORDER BY o.place_path, o.id",
        (bucket, STATUS_VERIFIED, collection, *places.below(path)),
    )
    if not rows and not made_in(cat, bucket, folder):
        raise MoveError(Why.GONE, places.join(*folder))
    return _files(rows)


def made_in(cat: Catalog, bucket: str, folder: Place) -> list[Place]:
    """The folders the user made at ``folder`` and below it."""
    return [one for one in cat.folders(bucket) if _is_in(one, folder)]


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
    made: dict[Place, Place] = {}  # folders the user made, and where each goes
    there: list[str] | None = None  # the names in the target, looked up once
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
            there = _names_in(cat, bucket, target) if there is None else there
            root = _under(target, _known_name(there, name) or name)
        for one in found:
            rest = one.shown[1][len(source[1]) + 1 :] if source[1] else one.shown[1]
            wanted.setdefault(one.key, (one, _under(root, rest)))
        for place in made_in(cat, bucket, source):
            below = places.join(*place)[len(places.join(*source)) :]
            made.setdefault(place, parse(places.join(*root) + below))
    chosen = _chosen(cat, bucket, keys)
    if chosen and target == TOP:
        raise MoveError(Why.NO_FOLDER)
    for one in chosen:
        wanted.setdefault(one.key, (one, _under(target, _name(one.shown[1]))))
    if not wanted and not made:
        raise MoveError(Why.NOTHING)
    moving = [pair for pair in wanted.values() if pair[0].shown != pair[1]]
    gone = {place for place, new in made.items() if place != new}
    kept = set(cat.folders(bucket)) - gone
    new = {made[place] for place in gone} - kept
    return MovePlan(
        bucket,
        tuple(_numbered(cat, bucket, moving, new, kept)),
        already=len(wanted) - len(moving),
        made=tuple(sorted(new)),
        gone=tuple(sorted(gone)),
    )


def plan_new(cat: Catalog, bucket: str, inside: Place, name: str) -> MovePlan:
    """What making the folder ``name`` in ``inside`` does. ``name`` can be a path: each folder of
    it that is not there yet is made. Raises MoveError."""
    if not any(part.strip() for part in name.split("/")):
        raise MoveError(Why.NO_NAME)
    target = folder(cat, bucket, inside, name)
    new = []
    place = target
    while place != TOP:
        above = parse(places.join(*place).rpartition("/")[0])
        if (place[0] if place[1] == "" else _name(place[1])) in _names_in(cat, bucket, above):
            break
        new.append(place)
        place = above
    if not new:
        raise MoveError(Why.THERE, places.join(*target))
    # No file moves, but none may have the name of the folder.
    for _ in _numbered(cat, bucket, [], set(new), set()):
        pass
    return MovePlan(bucket, (), made=tuple(sorted(new)))


def plan_remove(cat: Catalog, bucket: str, *folders: Place) -> MovePlan:
    """What removing empty folders does, with the empty folders in them. Raises MoveError."""
    if not folders or TOP in folders:
        raise MoveError(Why.NO_FOLDER_CHOSEN)
    gone: dict[Place, None] = {}
    for folder in folders:
        if _in_folder(cat, bucket, folder):
            raise MoveError(Why.NOT_EMPTY, places.join(*folder))
        gone.update(dict.fromkeys(made_in(cat, bucket, folder)))
    return MovePlan(bucket, (), gone=tuple(gone))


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


def _numbered(
    cat: Catalog,
    bucket: str,
    wanted: list[tuple[_File, Place]],
    made: set[Place],
    kept: set[Place],
    leaving: Iterable[str] = (),
) -> Iterator[Moved]:
    """The moves, with a number on the names that are taken. ``made`` are the folders that are
    made with them, ``kept`` those the user made before that stay,
    ``leaving`` the files whose names get free. Raises MoveError."""
    for place in made:
        if not places.is_folder(*place):
            raise MoveError(Why.TOO_LONG, places.join(*place))
    moving = {one.key for one, _ in wanted} | set(leaving)
    files: set[str] = set()
    folders = {_same(above) for one in kept for above in (places.join(*one), *_above(one))}
    for collection in {target[0] for _, target in wanted} | {place[0] for place in made}:
        for key, path in cat.query(
            "SELECT key, place_path FROM objects "
            "WHERE bucket = ? AND status = ? AND place_collection = ?",
            (bucket, STATUS_VERIFIED, collection),
        ):
            if key not in moving:
                files.add(_same(places.join(collection, path)))
                folders.update(_same(above) for above in _above((collection, path)))
    needed = [above for _, target in wanted for above in _above(target)]
    needed += [above for one in made for above in (places.join(*one), *_above(one))]
    for above in dict.fromkeys(needed):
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


def free_places(
    cat: Catalog, bucket: str, wanted: Iterable[tuple[str, Place]], gone: Iterable[str] = ()
) -> dict[str, Place]:
    """A free name for each key at the place where it is to be shown: numbered, as in ``plan``,
    when another file has it. The files of ``gone`` leave, so their names are free. A place in
    a folder that has the name of a file stays as it is."""
    files = [(_File(key, 0, place, place), place) for key, place in wanted]
    try:
        kept = set(cat.folders(bucket))
        return {one.key: one.target for one in _numbered(cat, bucket, files, set(), kept, gone)}
    except MoveError:
        return {one.key: place for one, place in files}


def _with_number(place: Place, number: int) -> Place:
    collection, path = place
    suffix = PurePosixPath(_name(path)).suffix
    stem = path[: len(path) - len(suffix)]
    return collection, f"{stem} ({number}){suffix}"


# Moving


def record_body(moves: MovePlan, moment: datetime, device: str) -> bytes:
    """One JSON line that says what this is, then one line per file, compressed with gzip."""
    folders = [(place, "made") for place in moves.made] + [(place, "gone") for place in moves.gone]
    lines: list[dict[str, object]] = [
        {
            "kind": KIND,
            "version": WITH_FOLDERS if folders else VERSION,
            "moved_at": moment.isoformat(timespec="seconds"),
            "device": device,
        }
    ]
    lines += [
        {"key": one.key, "collection": one.target[0], "rel_path": one.target[1]}
        for one in moves.files
    ]
    lines += [
        {"folder": what, "collection": place[0], "rel_path": place[1]} for place, what in folders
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
        # S3 can have the record all the same: its answer was lost, and then sending the
        # record again is refused, as the key is taken. Nobody else writes to this key.
        if reason(error) not in _KEY_TAKEN and not _is_recorded(s3, moves.bucket, key, error):
            raise MoveError(Why.NOT_RECORDED, reason(error)) from None
    return key


def _is_recorded(s3: Any, bucket: str, key: str, refused: Exception) -> bool:
    """Whether S3 has the record that it refused, or did not answer for. Raises MoveError when
    S3 does not say."""
    try:
        s3.head_object(Bucket=bucket, Key=key)
    except (ClientError, BotoCoreError) as error:
        if reason(error) in _NOT_THERE:
            return False
        raise MoveError(Why.NOT_CERTAIN, f"{reason(refused)}, {reason(error)}") from None
    return True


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
    if moves.nothing:
        raise MoveError(Why.THERE_ALREADY)
    with _ONE_AT_A_TIME, open_catalog() as cat:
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
        folders = set(cat.folders(moves.bucket))
        if not folders.issuperset(moves.gone) or not folders.isdisjoint(moves.made):
            raise MoveError(Why.CHANGED)
        record = _write_record(s3, moves, clock().astimezone(UTC), device or marker.device_name())
        found = [(one.key, *one.target) for one in moves.files]
        starts = range(0, max(1, len(found)), WRITE_ROWS)
        for start in starts:
            # Until the last step a sync sees that this move did not reach its end.
            last = start == starts[-1]
            rows = found[start : start + WRITE_ROWS]
            # Only the folders of this plan change: another one can be made, or come with a
            # sync, while the record is written.
            made, gone = (moves.made, moves.gone) if last else ((), ())
            _set_places(cat, moves.bucket, rows, {record: last}, made, gone)
    return record


def forget_folders(
    folders: Iterable[Place],
    bucket: str,
    *,
    s3: Any,
    open_catalog: Callable[[], Catalog] = catalog.open_catalog,
    device: str | None = None,
    clock: Clock = lambda: datetime.now(UTC),
) -> str | None:
    """After the files of ``folders`` were deleted from the archive: forget that the user made
    these folders or folders in them, so that they do not stay on the page with nothing in them.

    Returns the key of the record, or None when the user made none of them. Needs no admin
    role. Raises MoveError and CatalogError.
    """
    with open_catalog() as cat:
        gone = dict.fromkeys(
            one for folder in folders if folder != TOP for one in made_in(cat, bucket, folder)
        )
    if not gone:
        return None
    forgotten = MovePlan(bucket, (), gone=tuple(gone))
    return run(forgotten, s3=s3, open_catalog=open_catalog, device=device, clock=clock)


def _set_places(
    cat: Catalog,
    bucket: str,
    found: list[tuple[str, str, str]],
    records: dict[str, bool],
    made: tuple[Place, ...],
    gone: tuple[Place, ...],
) -> None:
    for attempt in range(1, WRITE_TRIES + 1):
        try:
            cat.set_places(bucket, found, records, None, None, made, gone)
            return
        except catalog.CatalogError as error:
            if attempt == WRITE_TRIES or not isinstance(error, catalog.CatalogBusy):
                raise MoveError(Why.NOT_IN_CATALOG, str(error)) from None
            time.sleep(attempt)


# Reading the records


@dataclass
class _Record:
    """What one record says."""

    files: dict[str, Place] = field(default_factory=dict)
    folders: dict[Place, bool] = field(default_factory=dict)  # made, or gone


def _record(body: bytes) -> _Record:
    """The files and folders of one record. Raises ValueError when it is not one."""
    found = _Record()
    folders = False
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
                if entry.get("version") not in (VERSION, WITH_FOLDERS):
                    raise _NewerVersion("made by a newer IceDepot")
                folders = entry["version"] == WITH_FOLDERS
                continue
            if folders and "folder" in entry:
                what, *folder = (entry.get(n) for n in ("folder", "collection", "rel_path"))
                if what not in ("made", "gone") or not places.is_folder(*folder):
                    raise ValueError("a folder with no usable place")
                found.folders[str(folder[0]), str(folder[1])] = what == "made"
                continue
            key, collection, path = (entry.get(n) for n in ("key", "collection", "rel_path"))
            if not isinstance(key, str) or not places.is_place(collection, path):
                raise ValueError("a file with no usable place")
            found.files[key] = (str(collection), str(path))
    return found


class _NewerVersion(ValueError):
    """A record that only a newer IceDepot can read."""


def _listed(s3: Any, bucket: str, prefix: str) -> list[tuple[str, str]]:
    """When S3 received each object under ``prefix``, and its key, in that order.

    Raises ClientError or BotoCoreError.
    """
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
    return sorted(
        (item["LastModified"].astimezone(UTC).isoformat(timespec="seconds"), str(item["Key"]))
        for page in pages
        for item in page.get("Contents", [])
    )


def read(s3: Any, bucket: str) -> Records:
    """The last place of every moved file, from the bucket's records, and their problems."""
    try:
        listed = _listed(s3, bucket, PREFIX)
    except (ClientError, BotoCoreError) as error:
        return _not_listed(PREFIX, error)
    return _read(s3, bucket, listed)


def _not_listed(prefix: str, error: Exception) -> Records:
    return Records(problems=[f"{prefix}: cannot be listed ({reason(error)})"], incomplete=True)


def _read(s3: Any, bucket: str, listed: list[tuple[str, str]]) -> Records:
    records = Records()

    def one(key: str) -> _Record | Exception:
        try:
            return _record(s3.get_object(Bucket=bucket, Key=key)["Body"].read())
        except (
            ClientError,
            BotoCoreError,
            OSError,
            EOFError,
            zlib.error,
            ValueError,
            RecursionError,
        ) as error:
            return error

    # The time S3 received a record orders the moves of all computers, whatever their clocks
    # say. Within one second the names decide: they start with the computer's own time.
    named = [(received, key) for received, key in listed if _RECORD.match(key)]
    records.problems += [f"{key}: not a move record" for _, key in listed if not _RECORD.match(key)]
    with ThreadPoolExecutor(READERS) as pool:
        for (received, key), found in zip(
            named, pool.map(one, [key for _, key in named]), strict=True
        ):
            if isinstance(found, (ClientError, BotoCoreError)):
                records.problems.append(f"{key}: cannot be read ({reason(found)})")
                records.incomplete = True
                continue
            if isinstance(found, Exception):
                records.problems.append(f"{key}: not a valid move record ({found})")
                if isinstance(found, _NewerVersion):
                    records.newer = True
                else:
                    records.names.append(key)
                continue
            records.names.append(key)
            for moved, place in found.files.items():
                records.places[moved] = (*place, received)
            for folder, made in found.folders.items():
                (records.folders.add if made else records.folders.discard)(folder)
    return records


# Following the records


@dataclass
class Followed:
    """What following the bucket's records did to a catalog."""

    moved: int = 0  # files shown in another place than before
    changed: bool = False  # the catalog changed, if only by the names of the records
    problems: list[str] = field(default_factory=list)
    incomplete: bool = False  # not every record was followed
    newer: bool = False  # because one of them needs a newer IceDepot


class _Changed(Exception):
    """The catalog followed another move meanwhile."""


def apply(
    cat: Catalog,
    bucket: str,
    records: Records,
    received: Mapping[str, str],
    known: Mapping[str, bool] | None = None,
) -> int:
    """Show each file at its place in the last record that names it, and the folders the user
    made. How many files moved.

    ``received`` says when S3 received each object under ``data/``: a file archived again after
    its last move is shown where it was archived. Nothing is done with ``records`` that are not
    complete: an older place could then win over the newer one of a record that is missing.
    ``known`` are the records the catalog knew before the bucket was listed: _Changed is raised
    when it knows others now, so a move made meanwhile is never undone.
    """
    if records.incomplete:
        return 0
    rows = cat.query(
        "SELECT key, place_collection, place_path, collection, rel_path FROM objects "
        "WHERE bucket = ?",
        (bucket,),
    )
    found = []
    for key, collection, path, *archived in rows:
        last = records.places.get(str(key))
        if last is None or key not in received:
            continue
        place = last[:2] if received[key] <= last[2] else tuple(archived)
        if place != (collection, path):
            found.append((str(key), str(place[0]), str(place[1])))

    def check() -> None:
        if known is not None and cat.move_records(bucket) != known:
            raise _Changed

    starts = range(0, max(1, len(found)), WRITE_ROWS)
    for start in starts:
        at_end = start == starts[-1]
        done = dict.fromkeys(records.names, True) if at_end else None
        rows = found[start : start + WRITE_ROWS]
        cat.set_places(bucket, rows, done, check, records.folders if at_end else None)
    return len(found)


def catch_up(s3: Any, bucket: str, cat: Catalog) -> Followed:
    """Follow the bucket's records when this catalog misses one of them.

    A catalog misses records when an older IceDepot saved it, when it comes from a copy made
    before a move, or when a move stopped between its record and the catalog. Then all of them
    are followed again, in their order. With none missing this is one list of ``_moves/``.
    Raises CatalogError when the catalog cannot be changed.
    """
    for _ in range(WRITE_TRIES):
        known = cat.move_records(bucket)
        try:
            listed = _listed(s3, bucket, PREFIX)
            if all(known.get(key, False) for _, key in listed if _RECORD.match(key)):
                return Followed()
            records = _read(s3, bucket, listed)
            received = {key: when for when, key in _listed(s3, bucket, DATA_PREFIX)}
        except (ClientError, BotoCoreError) as error:
            problem = f"{PREFIX}: cannot be compared ({reason(error)})"
            return Followed(problems=[problem], incomplete=True)
        try:
            moved = apply(cat, bucket, records, received, known)
        except _Changed:
            continue
        new = not records.incomplete and any(not known.get(name) for name in records.names)
        return Followed(
            moved,
            bool(moved) or new,
            records.problems,
            records.incomplete or records.newer,
            records.newer,
        )
    return Followed(problems=[f"{PREFIX}: files were moved meanwhile. Sync again"], incomplete=True)
