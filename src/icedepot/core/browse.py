# SPDX-License-Identifier: Apache-2.0
"""Folder view and timeline over the catalog (SPEC 4.3, specs/archive-browsing).

Everything here only reads the catalog: the verified objects of one bucket, by the collection
and path they are shown at (alias paths are found by search; ``core.moves`` changes where a file
is shown), and the variants recorded for them. The folders the user made are listed too, also with
no file in them.
Subfolders are grouped in SQL so a large folder is listed without loading every path.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any

from icedepot.core import file_icons, live_photos, media, places
from icedepot.core.catalog import STATUS_VERIFIED, Catalog, MediaRecord
from icedepot.core.search import WHEN_SQL

PAGE_SIZE = 200
MAX_PAGE_SIZE = 1000

_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_VERIFIED = f"o.bucket = ? AND o.status = '{STATUS_VERIFIED}'"


class BrowseError(ValueError):
    """A wrong value or a folder with no archived file; the message names it."""


class NotFound(BrowseError):
    """No archived file in that collection or folder."""


@dataclass(frozen=True)
class Item:
    """One archived file, with the preview variants recorded for it."""

    id: int
    sha256: str
    collection: str
    path: str
    size: int
    kind: str
    taken: str
    key: str = ""
    variants: tuple[str, ...] = ()
    # The video of a Live Photo, on the photo's item (core.live_photos).
    motion: Item | None = None

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]

    @property
    def day(self) -> str:
        return self.taken[:10]

    @property
    def thumb(self) -> str | None:
        """The grid thumbnail variant, when recorded."""
        return media.GRID if media.GRID in self.variants else None

    @property
    def still(self) -> str | None:
        """The largest stored still: photo preview (largest first), else poster, else grid
        thumbnail. An archive can hold previews of any size IceDepot made."""
        for variant in (*media.PHOTO_PREVIEWS, media.POSTER, media.GRID):
            if variant in self.variants:
                return variant
        return None

    @property
    def icon(self) -> str:
        """The icon shown when the file has no thumbnail, by its type (core.file_icons)."""
        return file_icons.icon_for(self.name)

    @property
    def type(self) -> str:
        """The type of the file in one word."""
        return file_icons.label_for(self.name)

    @property
    def clip(self) -> str | None:
        """The longest stored clip, when there is one."""
        return next((clip for clip in media.CLIPS if clip in self.variants), None)


@dataclass(frozen=True)
class Folder:
    """A collection or a folder, with the number and size of all files below it."""

    name: str
    path: str
    files: int
    size: int
    cover: str | None = None  # SHA-256 of its newest file with a grid thumbnail
    newest: str = ""  # the date of its newest file

    @property
    def day(self) -> str:
        return self.newest[:10]


# What the list of a folder can be sorted by, and whether the first choice is downwards: the
# newest and the largest first.
SORT_BY = {"name": False, "type": False, "date": True, "size": True}


@dataclass(frozen=True)
class Sort:
    """An order of the list of a folder. Folders come before files in every order, and equal
    ones are sorted by name."""

    by: str = "name"
    down: bool = False

    @property
    def text(self) -> str:
        return f"-{self.by}" if self.down else self.by

    def chosen(self, by: str) -> Sort:
        """The order after ``by`` is chosen: the other way round when it was chosen already."""
        return Sort(by, not self.down if by == self.by else SORT_BY[by])


BY_NAME = Sort()


def parse_sort(text: str | None) -> Sort:
    """The order written as ``size`` or, downwards, ``-size``. By name for anything else."""
    by = (text or "").removeprefix("-")
    return Sort(by, text != by) if by in SORT_BY else BY_NAME


@dataclass(frozen=True)
class Page:
    """A page of a grid: some items, and how many there are in all."""

    items: list[Item]
    total: int
    offset: int
    limit: int

    @property
    def has_previous(self) -> bool:
        return self.offset > 0

    @property
    def has_next(self) -> bool:
        return self.offset + len(self.items) < self.total


@dataclass(frozen=True)
class FolderView:
    collection: str
    path: str
    folders: list[Folder]
    files: Page
    parents: list[tuple[str, str]] = field(default_factory=list)
    files_size: int = 0  # of the files directly in the folder, on every page
    files_total: int = 0  # the same files; ``files.total`` leaves out the videos of Live Photos

    @property
    def total(self) -> int:
        """Files in the folder and in every folder below it."""
        return self.files_total + sum(folder.files for folder in self.folders)

    @property
    def size(self) -> int:
        """Bytes of the files in the folder and in every folder below it."""
        return self.files_size + sum(folder.size for folder in self.folders)


@dataclass(frozen=True)
class Branch:
    """A collection or a folder in the tree of the archive.

    ``folders`` holds the folders in it when the branch is open; they are not read otherwise.
    """

    name: str
    collection: str
    path: str  # empty for a collection
    files: int  # in it and in every folder below it
    has_folders: bool
    folders: tuple[Branch, ...] = ()
    current: bool = False

    @property
    def place(self) -> str:
        """The collection and the path in one text."""
        return places.join(self.collection, self.path)


@dataclass(frozen=True)
class Month:
    year: int
    month: int
    files: int

    @property
    def key(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


def _check_page(offset: int, limit: int) -> None:
    if offset < 0:
        raise BrowseError("The offset cannot be negative.")
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise BrowseError(f"The number of files must be between 1 and {MAX_PAGE_SIZE}.")


def clean_path(path: str) -> str:
    """A folder path with no empty, ``.`` or leading and trailing parts."""
    return "/".join(part for part in path.split("/") if part not in ("", "."))


def parse_month(text: str) -> tuple[int, int]:
    """Year and month from ``YYYY-MM``."""
    found = _MONTH.match(text.strip())
    if not found or not 1 <= int(found.group(2)) <= 12:
        raise BrowseError(f"{text!r} is not a month: write it as YYYY-MM, for example 2019-07.")
    return int(found.group(1)), int(found.group(2))


# The newest file of a group that has a grid thumbnail, as its date and SHA-256 in one text.
_COVER_SQL = f"max(CASE WHEN t.object_id IS NOT NULL THEN {WHEN_SQL} || ' ' || o.sha256 END)"
_COVER_JOIN = (
    "LEFT JOIN media m ON m.object_id = o.id "
    f"LEFT JOIN thumbs t ON t.object_id = o.id AND t.variant = '{media.GRID}'"
)


_FOLDER_SQL = f"count(*), coalesce(sum(o.size), 0), {_COVER_SQL}, max({WHEN_SQL})"


def _sorted(folders: list[Folder], sort: Sort) -> list[Folder]:
    """``folders``, which are in the order of their names, in the order ``sort``."""
    if sort.by == "name":
        return folders[::-1] if sort.down else folders
    if sort.by == "type":
        return folders
    return sorted(
        folders, key=lambda f: f.size if sort.by == "size" else f.newest, reverse=sort.down
    )


def _cover(text: str | None) -> str | None:
    return text.rsplit(" ", 1)[-1] if text else None


_LOWER = str.maketrans({chr(code): chr(code + 32) for code in range(ord("A"), ord("Z") + 1)})


def _name_order(name: str) -> tuple[bytes, bytes]:
    """The order of names in SQL's NOCASE, then of their letters."""
    parts = (name.translate(_LOWER), name)
    return parts[0].encode("utf-8", "surrogatepass"), parts[1].encode("utf-8", "surrogatepass")


def _made(cat: Catalog, bucket: str | None, collection: str, prefix: str) -> dict[str, bool]:
    """The folders directly under ``prefix`` that are there because the user made them, or a
    folder in them, and whether that is so."""
    found: dict[str, bool] = {}
    for one, path in cat.folders(bucket):
        if one == collection and path.startswith(prefix) and len(path) > len(prefix):
            name, _, below = path[len(prefix) :].partition("/")
            found[name] = found.get(name, False) or bool(below)
    return found


def _made_collections(cat: Catalog, bucket: str | None) -> dict[str, bool]:
    """The same for the collections."""
    found: dict[str, bool] = {}
    for collection, path in cat.folders(bucket):
        found[collection] = found.get(collection, False) or bool(path)
    return found


def _with_made(folders: list[Folder], made: dict[str, bool], prefix: str | None) -> list[Folder]:
    """``folders`` with those of ``made`` that hold no file, by name. ``prefix`` is None for
    collections."""
    known = {folder.name for folder in folders}
    empty = [
        Folder(name, "" if prefix is None else f"{prefix}{name}", 0, 0)
        for name in made
        if name not in known
    ]
    return sorted(folders + empty, key=lambda f: _name_order(f.name)) if empty else folders


def _a_folder(row: tuple[Any, ...], path: str) -> Folder:
    """The folder of a row: its name, then _FOLDER_SQL."""
    return Folder(row[0], path, int(row[1]), int(row[2]), _cover(row[3]), row[4] or "")


def collections(cat: Catalog, bucket: str | None, sort: Sort = BY_NAME) -> list[Folder]:
    """The collections of ``bucket``, by name ignoring case or in the order ``sort``. None with
    no bucket."""
    rows = cat.query(
        f"SELECT o.place_collection, {_FOLDER_SQL} "  # noqa: S608
        f"FROM objects o {_COVER_JOIN} WHERE {_VERIFIED} "
        "GROUP BY o.place_collection ORDER BY o.place_collection COLLATE NOCASE",
        (bucket,),
    )
    found = _with_made([_a_folder(row, "") for row in rows], _made_collections(cat, bucket), None)
    return _sorted(found, sort)


def collection_names(cat: Catalog, bucket: str | None) -> list[str]:
    """Every collection name in use in ``bucket``, sorted ignoring case. None with no bucket.

    Unlike ``collections``, a collection counts when it only holds copies of files archived in
    another one: these are recorded as other paths.
    """
    rows = cat.query(
        f"SELECT o.place_collection AS name FROM objects o WHERE {_VERIFIED} "  # noqa: S608
        "UNION SELECT a.collection FROM aliases a JOIN objects o ON o.id = a.object_id "
        f"WHERE {_VERIFIED} ORDER BY name COLLATE NOCASE",
        (bucket, bucket),
    )
    return [str(name) for (name,) in rows]


def _build(cat: Catalog, ids: list[int]) -> dict[int, Item]:
    if not ids:
        return {}
    marks = ", ".join("?" for _ in ids)
    rows = cat.query(
        f"SELECT o.id, o.sha256, o.place_collection, o.place_path, o.size, m.kind, {WHEN_SQL}, "  # noqa: S608
        f"o.key FROM objects o LEFT JOIN media m ON m.object_id = o.id WHERE o.id IN ({marks})",
        ids,
    )
    variants: dict[int, list[str]] = {}
    for object_id, variant in cat.query(
        f"SELECT object_id, variant FROM thumbs WHERE object_id IN ({marks})",  # noqa: S608
        ids,
    ):
        variants.setdefault(int(object_id), []).append(str(variant))
    return {
        int(row[0]): Item(
            id=int(row[0]),
            sha256=row[1],
            collection=row[2],
            path=row[3],
            size=int(row[4]),
            kind=row[5] or media.kind_of(row[3]),
            taken=row[6] or "",
            key=row[7],
            variants=tuple(sorted(variants.get(int(row[0]), []))),
        )
        for row in rows
    }


def _folder(item: Item) -> tuple[str, str]:
    return item.collection, item.path.rpartition("/")[0]


def items(cat: Catalog, ids: list[int]) -> list[Item]:
    """The items of ``ids``, in that order, with Live Photos kept together.

    The video of a Live Photo is set as the ``motion`` of its photo, and left out when both are
    shown in one folder, so a page can hold fewer items than ``ids``.
    """
    found = _build(cat, ids)
    paired = live_photos.partners(cat, ids)
    others = _build(cat, [other for other in paired.values() if other not in found])
    result = []
    for object_id in ids:
        item = found[object_id]
        other = paired.get(object_id)
        if other is None:
            result.append(item)
            continue
        part = found.get(other) or others.get(other)
        if item.kind != media.VIDEO:
            result.append(replace(item, motion=part))
        elif part is None or _folder(part) != _folder(item):
            result.append(item)  # moved apart from its photo: its own folder shows it
    return result


def by_key(cat: Catalog, bucket: str, keys: list[str]) -> dict[str, Item]:
    """The items of ``keys`` that are still in the catalog, by key, for their pictures."""
    ids = [found.id for key in keys if (found := cat.object_by_key(key, bucket)) is not None]
    return {item.key: item for item in _build(cat, ids).values()}


@dataclass(frozen=True)
class Details:
    """All the catalog knows about one file, for the page of that file."""

    item: Item
    media: MediaRecord | None = None
    other_paths: tuple[str, ...] = ()  # without the place where it is shown
    archived_at: str | None = None  # when its archive run started
    moved_from: str | None = None  # the path it was archived from, when shown in another place

    @property
    def folder(self) -> str:
        return self.item.path.rpartition("/")[0]


def details(cat: Catalog, bucket: str | None, object_id: int) -> Details:
    """One verified file of ``bucket``. Raises NotFound when it is not one."""
    found = cat.object_by_id(object_id)
    if found is None or found.status != STATUS_VERIFIED or found.bucket != bucket:
        raise NotFound("This file is not in the archive.")
    # On its own page, the video of a Live Photo is shown too.
    item = next(iter(items(cat, [object_id])), None) or _build(cat, [object_id])[object_id]
    batch = cat.batch(found.batch_id) if found.batch_id else None
    return Details(
        item=item,
        media=cat.media_for(object_id),
        other_paths=tuple(
            path for path in cat.alias_paths(object_id) if path != places.join(*found.place)
        ),
        archived_at=batch.started_at if batch else None,
        moved_from=None
        if found.place == (found.collection, found.rel_path)
        else f"{found.collection}/{found.rel_path}",
    )


_BY_NAME_SQL = "o.place_path COLLATE NOCASE, o.id"


def _sorted_files(
    cat: Catalog,
    where: str,
    params: list[object],
    total: int,
    sort: Sort,
    offset: int,
    limit: int,
) -> tuple[list[int], int]:
    """The ids of one page of the ``total`` files of a folder, and how many the videos of Live
    Photos leave to show on all pages. Those videos are on the line of their photo: they are
    taken out before the page is cut, or it could hold few lines or none."""
    way = "DESC" if sort.down else "ASC"
    order = {
        "name": f"o.place_path COLLATE NOCASE {way}, o.id {way}",
        "size": f"o.size {way}, {_BY_NAME_SQL}",
        "date": f"{WHEN_SQL} {way}, {_BY_NAME_SQL}",
        "type": _BY_NAME_SQL,  # the catalog does not hold it
    }[sort.by]
    files = f"FROM objects o LEFT JOIN media m ON m.object_id = o.id WHERE {where}"
    videos = [
        int(row[0])
        for row in cat.query(
            f"SELECT o.id {files} AND m.kind = ? AND m.duration_s <= ?",
            [*params, media.VIDEO, live_photos.MAX_MOTION_SECONDS],
        )
    ]
    paired = live_photos.partners(cat, videos)
    if sort.by != "type" and not paired:
        rows = cat.query(
            f"SELECT o.id {files} ORDER BY {order} LIMIT ? OFFSET ?", [*params, limit, offset]
        )
        return [int(row[0]) for row in rows], total
    rows = cat.query(f"SELECT o.id, o.place_path {files} ORDER BY {order}", params)
    if sort.by == "type":
        rows.sort(key=lambda row: file_icons.label_for(row[1]), reverse=sort.down)
    here = {int(row[0]) for row in rows}
    # The video of a photo that is shown in another folder has a line of its own.
    ids = [int(row[0]) for row in rows if paired.get(int(row[0])) not in here]
    return ids[offset : offset + limit], len(ids)


def folder(
    cat: Catalog,
    bucket: str | None,
    collection: str,
    path: str = "",
    *,
    offset: int = 0,
    limit: int = PAGE_SIZE,
    sort: Sort = BY_NAME,
) -> FolderView:
    """The subfolders of a folder and a page of the files directly in it, both by name ignoring
    case or in the order ``sort``.

    Raises NotFound when no verified file of ``bucket`` is in that collection and folder, and
    the user did not make it.
    """
    _check_page(offset, limit)
    path = clean_path(path)
    prefix = f"{path}/" if path else ""
    start = len(prefix) + 1
    # The rest of the path after the folder's prefix, and its first part.
    rest = f"substr(o.place_path, {start})"
    where = f"{_VERIFIED} AND o.place_collection = ? AND substr(o.place_path, 1, ?) = ?"
    params: list[object] = [bucket, collection, len(prefix), prefix]
    folders = [
        _a_folder(row, f"{prefix}{row[0]}")
        for row in cat.query(
            f"SELECT substr({rest}, 1, instr({rest}, '/') - 1) AS name, "  # noqa: S608
            f"{_FOLDER_SQL} FROM objects o {_COVER_JOIN} "
            f"WHERE {where} AND instr({rest}, '/') > 0 "
            "GROUP BY name ORDER BY name COLLATE NOCASE, name",
            params,
        )
    ]
    folders = _with_made(folders, _made(cat, bucket, collection, prefix), prefix)
    files_where = f"{where} AND instr({rest}, '/') = 0"
    total, size = cat.query(
        f"SELECT count(*), coalesce(sum(o.size), 0) FROM objects o WHERE {files_where}",  # noqa: S608
        params,
    )[0]
    if not folders and not total and (collection, path) not in cat.folders(bucket):
        place = f"{collection}/{path}" if path else collection
        raise NotFound(f"There is no folder {place} in the archive.")
    ids, shown = _sorted_files(cat, files_where, params, int(total), sort, offset, limit)
    parts = path.split("/") if path else []
    parents = [(collection, "")] + [
        (part, "/".join(parts[: index + 1])) for index, part in enumerate(parts)
    ]
    return FolderView(
        collection=collection,
        path=path,
        folders=_sorted(folders, sort),
        files=Page(items(cat, ids), shown, offset, limit),
        parents=parents,
        files_size=int(size),
        files_total=int(total),
    )


def branches(cat: Catalog, bucket: str | None, collection: str, path: str = "") -> list[Branch]:
    """The folders directly in a folder, closed, sorted by name ignoring case. Empty when it
    has none or does not exist."""
    path = clean_path(path)
    prefix = f"{path}/" if path else ""
    # The rest of the path after the folder's prefix, then what follows its first part.
    rest = f"substr(o.place_path, {len(prefix) + 1})"
    after = f"substr({rest}, instr({rest}, '/') + 1)"
    rows = cat.query(
        f"SELECT substr({rest}, 1, instr({rest}, '/') - 1) AS name, count(*), "  # noqa: S608
        f"max(instr({after}, '/') > 0) FROM objects o WHERE {_VERIFIED} AND o.place_collection = ? "
        f"AND substr(o.place_path, 1, ?) = ? AND instr({rest}, '/') > 0 "
        "GROUP BY name ORDER BY name COLLATE NOCASE, name",
        (bucket, collection, len(prefix), prefix),
    )
    made = _made(cat, bucket, collection, prefix)
    return _branches(
        [
            Branch(row[0], collection, f"{prefix}{row[0]}", int(row[1]), bool(row[2]))
            for row in rows
        ],
        [Branch(name, collection, f"{prefix}{name}", 0, below) for name, below in made.items()],
    )


def _branches(found: list[Branch], made: list[Branch]) -> list[Branch]:
    """The branches ``found`` by their files with those the user ``made``, by name."""
    if not made:
        return found
    merged = {branch.name: branch for branch in found}
    for branch in made:
        known = merged.get(branch.name, branch)
        merged[branch.name] = replace(known, has_folders=known.has_folders or branch.has_folders)
    return sorted(merged.values(), key=lambda branch: _name_order(branch.name))


def tree(
    cat: Catalog, bucket: str | None, collection: str = "", path: str = ""
) -> tuple[Branch, ...]:
    """Every collection of ``bucket``, with the way to one folder open and that folder marked."""
    path = clean_path(path)
    rows = cat.query(
        "SELECT o.place_collection, count(*), max(instr(o.place_path, '/') > 0) FROM objects o "  # noqa: S608
        f"WHERE {_VERIFIED} GROUP BY o.place_collection ORDER BY o.place_collection COLLATE NOCASE",
        (bucket,),
    )

    def grown(branch: Branch) -> Branch:
        inside = f"{branch.path}/" if branch.path else ""
        if branch.collection != collection or not f"{path}/".startswith(inside):
            return branch
        below = branches(cat, bucket, collection, branch.path) if branch.has_folders else []
        return replace(
            branch, folders=tuple(grown(one) for one in below), current=branch.path == path
        )

    made = _made_collections(cat, bucket)
    top = _branches(
        [Branch(row[0], row[0], "", int(row[1]), bool(row[2])) for row in rows],
        [Branch(name, name, "", 0, below) for name, below in made.items()],
    )
    return tuple(grown(branch) for branch in top)


def timeline(cat: Catalog, bucket: str | None) -> list[Month]:
    """The months that have verified files of ``bucket``, newest first."""
    rows = cat.query(
        f"SELECT substr({WHEN_SQL}, 1, 7) AS month, count(*) FROM objects o "  # noqa: S608
        f"LEFT JOIN media m ON m.object_id = o.id WHERE {_VERIFIED} "
        "GROUP BY month ORDER BY month DESC",
        (bucket,),
    )
    months = []
    for row in rows:
        found = _MONTH.match(row[0] or "")
        if found:
            months.append(Month(int(found.group(1)), int(found.group(2)), int(row[1])))
    return months


def month(
    cat: Catalog,
    bucket: str | None,
    year: int,
    month_number: int,
    *,
    offset: int = 0,
    limit: int = PAGE_SIZE,
) -> Page:
    """A page of the verified files of ``bucket`` dated in that month, oldest first."""
    _check_page(offset, limit)
    where = f"{_VERIFIED} AND substr({WHEN_SQL}, 1, 7) = ?"
    params: list[object] = [bucket, f"{year:04d}-{month_number:02d}"]
    source = f"FROM objects o LEFT JOIN media m ON m.object_id = o.id WHERE {where}"
    total = int(cat.query(f"SELECT count(*) {source}", params)[0][0])
    ids = [
        int(row[0])
        for row in cat.query(
            f"SELECT o.id {source} ORDER BY {WHEN_SQL}, o.id LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
    ]
    return Page(items(cat, ids), total, offset, limit)
