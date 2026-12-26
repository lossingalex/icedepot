# SPDX-License-Identifier: Apache-2.0
"""Where the files of a folder are in S3 (specs/archive-browsing).

A file keeps the key it was archived with. A move changes only where IceDepot shows it
(``core.moves``), so a folder that is shown can have its files in another S3 folder, or in
several. This says which ones, from the catalog alone, and gives the address that opens an S3
folder in the AWS console.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import quote

from icedepot.core import catalog, places
from icedepot.core.catalog import STATUS_VERIFIED, Catalog
from icedepot.core.moves import Place
from icedepot.core.plan import DATA_PREFIX

# The address docs/aws-access.md gives for the bucket. AWS sends it on to the region's console.
CONSOLE = "https://s3.console.aws.amazon.com/s3/buckets"


@dataclass(frozen=True)
class S3Folder:
    """A folder of the bucket that holds files of the folder shown."""

    prefix: str  # such as ``data/trips/Samui/``
    files: int  # files of the folder shown that are in it
    holds: int  # archived files in it, shown in this folder or in another one
    url: str


@dataclass(frozen=True)
class InS3:
    """The S3 folders that hold the files of a folder: the one of the same name first, then
    those with the most files."""

    folders: tuple[S3Folder, ...]
    own: str  # the S3 folder of the same name
    more: int = 0  # how many are not listed

    @property
    def same(self) -> S3Folder | None:
        """The S3 folder of the same name, when it holds what the folder shows and no more."""
        if len(self.folders) + self.more != 1:
            return None
        only = self.folders[0]
        return only if only.prefix == self.own and only.files == only.holds else None


def console_url(bucket: str, prefix: str) -> str:
    """The address of a folder of the bucket in the AWS console."""
    region = catalog.bucket_region(bucket)
    fields = [f"region={region}"] if region else []
    fields.append(f"prefix={quote(prefix, safe='/')}")
    return f"{CONSOLE}/{quote(bucket, safe='')}?{'&'.join(fields)}"


def find(cat: Catalog, bucket: str, folder: Place, limit: int | None = None) -> InS3:
    """The S3 folders with the files shown in ``folder``, at any depth. None for an empty one.

    Only the first ``limit`` are given, with the number of the others.
    """
    collection, path = folder
    own = _as_key(f"{DATA_PREFIX}{places.join(collection, path)}/")
    start = len(path) + 2 if path else 1  # of the path inside it, counted from 1
    where = (
        "bucket = ? AND status = ? AND place_collection = ? AND place_path >= ? AND place_path < ?"
    )
    params = (bucket, STATUS_VERIFIED, collection, *places.below(path))
    total, at_home = cat.query(
        f"SELECT count(*), coalesce(sum(substr(key, 1, ?) = ?), 0) FROM objects WHERE {where}",  # noqa: S608
        (len(own), own, *params),
    )[0]
    found = {own: int(at_home)} if at_home else {}
    if at_home < total:
        elsewhere = cat.query(
            f"SELECT key, substr(place_path, ?) FROM objects WHERE {where} "  # noqa: S608
            "AND substr(key, 1, ?) != ?",
            (start, *params, len(own), own),
        )
        files = [(str(key), str(rest)) for key, rest in elsewhere]
        found |= _grouped(files, lambda prefix: _holds(cat, bucket, prefix))
        holder = _above(own, found)
        if at_home and holder:  # it holds the files of ``own`` too
            found[holder] += int(at_home)
    ordered = sorted(found.items(), key=lambda one: (one[0] != own, -one[1], one[0]))
    listed = ordered if limit is None else ordered[:limit]
    return InS3(
        tuple(
            S3Folder(prefix, count, _holds(cat, bucket, prefix), console_url(bucket, prefix))
            for prefix, count in listed
        ),
        own,
        more=len(ordered) - len(listed),
    )


def _as_key(text: str) -> str:
    """Names as keys write them: the catalog can hold a name in another Unicode form."""
    return unicodedata.normalize("NFC", text)


def _holds(cat: Catalog, bucket: str, prefix: str) -> int:
    """How many archived files are in an S3 folder, at any depth."""
    rows = cat.query(
        "SELECT count(*) FROM objects WHERE bucket = ? AND status = ? AND key >= ? AND key < ?",
        (bucket, STATUS_VERIFIED, *places.below(prefix[:-1])),
    )
    return int(rows[0][0])


def _grouped(files: Iterable[tuple[str, str]], holds: Callable[[str], int]) -> dict[str, int]:
    """S3 folders for files given as (key, path in the folder shown), with their number.

    A folder that was moved as a whole is one S3 folder: its files have the same path in it as
    in the folder shown, so what comes before that path, the root, is the same for all of them.
    """
    # By root, then by subfolder of the folder shown: the deepest S3 folder of all, and how many.
    roots: dict[str, dict[str, tuple[str, int]]] = {}
    for key, rest in files:
        inside = _as_key(f"/{rest}").rpartition("/")[0]  # "" for a file directly in the folder
        directory = key.rpartition("/")[0]
        alike = directory.endswith(inside)
        root = directory[: len(directory) - len(inside)] if alike else directory
        groups = roots.setdefault(root, {})
        part = inside.split("/")[1] if inside and alike else ""
        known, count = groups.get(part, (directory, 0))
        groups[part] = (_shared(known, directory), count + 1)
    counted: dict[str, int] = {}
    for root, groups in roots.items():
        together = sum(count for _, count in groups.values())
        # Several subfolders are one S3 folder when most of what is in it is shown here.
        if len(groups) > 1 and holds(f"{root}/") <= 2 * together:
            groups = {"": (root, together)}
        for directory, count in groups.values():
            counted[f"{directory}/"] = counted.get(f"{directory}/", 0) + count
    merged: dict[str, int] = {}
    for prefix in sorted(counted, key=len):  # a folder before those in it
        into = _above(prefix, merged) or prefix
        merged[into] = merged.get(into, 0) + counted[prefix]
    return merged


def _shared(one: str, other: str) -> str:
    """The deepest folder that holds both."""
    if one == other:
        return one
    names = []
    for a, b in zip(one.split("/"), other.split("/"), strict=False):
        if a != b:
            break
        names.append(a)
    return "/".join(names)


def _above(prefix: str, known: dict[str, int]) -> str | None:
    """The folder of ``known`` that holds ``prefix``, or None."""
    folder = prefix[:-1]
    while "/" in folder:
        folder = folder.rpartition("/")[0]
        if f"{folder}/" in known:
            return f"{folder}/"
    return None
