# SPDX-License-Identifier: Apache-2.0
"""Live Photos: a still and its short video kept together (specs/archive-browsing).

A Live Photo is two files on disk: a photo and a video of about 3 seconds with the same name
before the extension, in the same folder (``IMG_0001.HEIC`` and ``IMG_0001.MOV``). Apple Photos
exports them that way and so does copying from an iPhone. Here a verified photo and a verified
video of the same bucket and collection, in the same folder, with the same name before the
extension, the video ``MAX_MOTION_SECONDS`` long or shorter, are one Live Photo.

The catalog's paths can come from the bucket (a sync or a rebuild), so the paths alone are not
trusted: the two must also be stored next to each other, under keys with the same folder and
the same name before the extension. A number that the archive added to one of them, as in
``IMG_0001 (2).MOV``, is accepted to show the pair, but not to delete the video with its photo.

Everything here only reads the catalog. A video whose length is not recorded is never paired,
so it stays visible on its own.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from icedepot.core import media
from icedepot.core.catalog import STATUS_VERIFIED, Catalog

MAX_MOTION_SECONDS = 5.0
QUERY_IDS = 10_000  # SQLite takes 32,766 values in one query
_NUMBER = re.compile(r" \(\d+\)$")  # added by core.plan.numbered_key


def stem(rel_path: str) -> str | None:
    """The path without its extension, or None when the name has no extension."""
    folder, _, name = rel_path.rpartition("/")
    base, dot, extension = name.rpartition(".")
    if not dot or not base or not extension:
        return None
    return f"{folder}/{base}" if folder else base


def _glob(text: str) -> str:
    """Make GLOB's special characters literal: ``[`` first, as the others add brackets."""
    return text.replace("[", "[[]").replace("*", "[*]").replace("?", "[?]")


def _is_motion(kind: str | None, duration: float | None) -> bool:
    return kind == media.VIDEO and duration is not None and duration <= MAX_MOTION_SECONDS


def _stored_together(one_key: str, other_key: str) -> bool:
    """Whether two keys have one folder and one name, apart from a number the archive added."""
    one, other = stem(one_key), stem(other_key)
    if one is None or other is None:
        return False
    return _NUMBER.sub("", one) == _NUMBER.sub("", other)


def _siblings(
    cat: Catalog, object_id: int, key: str, path_stem: str
) -> list[tuple[int, str, float | None]]:
    """Verified objects of the same bucket and collection whose path is ``path_stem.<ext>``
    and that are stored next to ``key``, the key of ``object_id``.

    Each is (id, kind, duration); kind falls back to the file name when there is no media record.
    """
    rows = cat.query(
        "SELECT s.id, s.key, m.kind, s.rel_path, m.duration_s FROM objects p "
        "JOIN objects s ON s.bucket IS p.bucket AND s.collection = p.collection "
        "LEFT JOIN media m ON m.object_id = s.id "
        "WHERE p.id = ? AND s.id != p.id AND s.status = ? AND s.rel_path GLOB ?",
        (object_id, STATUS_VERIFIED, f"{_glob(path_stem)}.*"),
    )
    found = []
    for sibling_id, sibling_key, kind, path, duration in rows:
        if stem(str(path)) != path_stem or not _stored_together(key, str(sibling_key)):
            continue
        own_kind = str(kind or media.kind_of(str(path)))
        found.append((int(sibling_id), own_kind, None if duration is None else float(duration)))
    return found


def partners(cat: Catalog, object_ids: Iterable[int]) -> dict[int, int]:
    """For each of ``object_ids`` that is part of a Live Photo, the id of the other part.

    Only verified objects count. When a folder holds more than one candidate (a rare name
    clash), the one with the lowest id is taken, so the answer is the same every time.
    """
    ids = list(dict.fromkeys(object_ids))
    if not ids:
        return {}
    rows: list[tuple[Any, ...]] = []
    for start in range(0, len(ids), QUERY_IDS):
        some = ids[start : start + QUERY_IDS]
        marks = ", ".join("?" for _ in some)
        rows += cat.query(
            "SELECT o.id, o.key, o.rel_path, m.kind, m.duration_s FROM objects o "  # noqa: S608
            f"LEFT JOIN media m ON m.object_id = o.id WHERE o.id IN ({marks}) AND o.status = ?",
            [*some, STATUS_VERIFIED],
        )
    result: dict[int, int] = {}
    for object_id, key, path, kind, duration in rows:
        path_stem = stem(str(path))
        if path_stem is None:
            continue
        own_kind = kind or media.kind_of(str(path))
        siblings = _siblings(cat, int(object_id), str(key), path_stem)
        if own_kind == media.PHOTO:
            matches = [sid for sid, skind, sdur in siblings if _is_motion(skind, sdur)]
        elif _is_motion(own_kind, None if duration is None else float(duration)):
            matches = [sid for sid, skind, _ in siblings if skind == media.PHOTO]
        else:
            continue
        if matches:
            result[int(object_id)] = min(matches)
    return result


def videos_of(cat: Catalog, photo_ids: Iterable[int]) -> dict[int, int]:
    """For each photo of ``photo_ids`` that is a Live Photo, the id of the video to delete with it.

    The keys of the two must be the same before the extension, with no number apart: a video
    left out by this stays archived as a file of its own.
    A video that another photo outside ``photo_ids`` is also paired with (``IMG_0001.JPG``
    next to ``IMG_0001.DNG``) is left out: it still belongs to that photo.
    """
    ids = list(dict.fromkeys(photo_ids))
    result: dict[int, int] = {}
    for own_id, other_id in partners(cat, ids).items():
        photo, video = cat.object_by_id(own_id), cat.object_by_id(other_id)
        path_stem = stem(video.rel_path) if video is not None else None
        if photo is None or video is None or path_stem is None:
            continue
        if stem(photo.key) != stem(video.key):
            continue
        photos = {
            sid
            for sid, kind, _ in _siblings(cat, other_id, video.key, path_stem)
            if kind == media.PHOTO
        }
        if own_id in photos and photos <= set(ids):
            result[own_id] = other_id
    return result


def with_partners(cat: Catalog, object_ids: Iterable[int]) -> list[int]:
    """``object_ids`` in order, each followed by the other part of its Live Photo, once."""
    ids = list(dict.fromkeys(object_ids))
    paired = partners(cat, ids)
    result: list[int] = []
    seen: set[int] = set()
    for object_id in ids:
        for one in (object_id, paired.get(object_id)):
            if one is not None and one not in seen:
                seen.add(one)
                result.append(one)
    return result
