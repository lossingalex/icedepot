# SPDX-License-Identifier: Apache-2.0
"""Read media metadata from ISO base media files (MP4, MOV and HEIC) without any tool.

Videos (MP4, MOV) and HEIC photos share one box structure. This module reads only the small
boxes it needs: a video's duration, size, rotation, creation time and QuickTime tags, and a
HEIC photo's size, rotation and EXIF block. It reads the file only, with limits on how many
boxes and bytes it looks at, so a damaged or hostile file cannot make it read without end.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import BinaryIO

MAX_BOXES = 4096  # per level
MAX_DEPTH = 8
MAX_SMALL_BOX = 4 * 1024 * 1024  # boxes read whole (metadata), never media data
MAX_EXIF = 1024 * 1024
_EPOCH_1904 = datetime(1904, 1, 1, tzinfo=UTC)

# QuickTime metadata keys (moov/meta) and user data (moov/udta) that IceDepot reads.
CREATION_DATE = "com.apple.quicktime.creationdate"
LOCATION = "com.apple.quicktime.location.ISO6709"
MAKE = "com.apple.quicktime.make"
MODEL = "com.apple.quicktime.model"
USER_LOCATION = "location"  # moov/udta/(c)xyz


class BoxError(Exception):
    """The file is not an ISO base media file IceDepot can read."""


@dataclass(frozen=True)
class Box:
    kind: bytes
    start: int  # first byte of the payload
    end: int  # first byte after the box


@dataclass(frozen=True)
class Movie:
    """What a video's boxes say. Width and height are as the video is shown."""

    duration_s: float | None = None
    width: int | None = None
    height: int | None = None
    created: datetime | None = None
    tags: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Still:
    """What a HEIC photo's boxes say. Width and height are as the photo is shown."""

    width: int | None = None
    height: int | None = None
    exif: bytes | None = None
    rotated: bool = False  # a rotation box turned the picture (EXIF orientation is then ignored)


def boxes(f: BinaryIO, start: int, end: int) -> list[Box]:
    """The boxes between ``start`` and ``end``, stopping at the first one that does not fit."""
    found: list[Box] = []
    position = start
    while position + 8 <= end and len(found) < MAX_BOXES:
        f.seek(position)
        header = f.read(8)
        if len(header) < 8:
            break
        size, kind = struct.unpack(">I4s", header)
        payload = position + 8
        if size == 1:
            large = f.read(8)
            if len(large) < 8:
                break
            size = struct.unpack(">Q", large)[0]
            payload += 8
        elif size == 0:
            size = end - position
        if size < payload - position or position + size > end:
            break
        found.append(Box(kind, payload, position + size))
        position += size
    return found


def _file_end(f: BinaryIO) -> int:
    f.seek(0, 2)
    return f.tell()


def _child(f: BinaryIO, box: Box, kind: bytes) -> Box | None:
    return next((b for b in boxes(f, box.start, box.end) if b.kind == kind), None)


def _payload(f: BinaryIO, box: Box, limit: int = MAX_SMALL_BOX) -> bytes:
    if box.end - box.start > limit:
        raise BoxError(f"a {box.kind.decode('latin-1')} box is too large")
    f.seek(box.start)
    return f.read(box.end - box.start)


# Videos


def read_movie(path: Path) -> Movie:
    """Duration, shown size, creation time and QuickTime tags of an MP4 or MOV file."""
    with path.open("rb") as f:
        try:
            return _movie(f)
        except (IndexError, struct.error) as error:
            raise BoxError("a box is damaged") from error


def _movie(f: BinaryIO) -> Movie:
    top = boxes(f, 0, _file_end(f))
    moov = next((b for b in top if b.kind == b"moov"), None)
    if moov is None:
        raise BoxError("the video has no movie header")
    duration, created = _mvhd(f, moov)
    width, height = _video_track_size(f, moov)
    tags = {**_user_data(f, moov), **_quicktime_keys(f, moov)}
    return Movie(duration, width, height, created, tags)


def _mvhd(f: BinaryIO, moov: Box) -> tuple[float | None, datetime | None]:
    box = _child(f, moov, b"mvhd")
    if box is None:
        return None, None
    data = _payload(f, box)
    try:
        if data[:1] == b"\x01":
            created, _, scale, length = struct.unpack_from(">QQIQ", data, 4)
        else:
            created, _, scale, length = struct.unpack_from(">IIII", data, 4)
    except struct.error:
        return None, None
    duration = round(length / scale, 3) if scale and length not in (0, 0xFFFFFFFF) else None
    try:
        moment = _EPOCH_1904 + timedelta(seconds=created) if created else None
    except OverflowError:
        moment = None  # a date past the year 9999: unknown, the rest of the header is still used
    return duration, moment


def _video_track_size(f: BinaryIO, moov: Box) -> tuple[int | None, int | None]:
    for trak in (b for b in boxes(f, moov.start, moov.end) if b.kind == b"trak"):
        mdia = _child(f, trak, b"mdia")
        hdlr = _child(f, mdia, b"hdlr") if mdia else None
        if hdlr is None or _payload(f, hdlr)[8:12] != b"vide":
            continue
        tkhd = _child(f, trak, b"tkhd")
        if tkhd is None:
            continue
        data = _payload(f, tkhd)
        # Version 1 has 64-bit times: 12 more bytes before the matrix.
        matrix_at = 40 + (12 if data[:1] == b"\x01" else 0)
        try:
            a, b, _, c, d = struct.unpack_from(">iiiii", data, matrix_at)
            width, height = struct.unpack_from(">II", data, matrix_at + 36)
        except struct.error:
            continue
        width, height = width >> 16, height >> 16
        if not width or not height:
            continue
        # A quarter turn (a and d zero, b and c not) swaps the shown width and height.
        if a == 0 and d == 0 and b != 0 and c != 0:
            width, height = height, width
        return width, height
    return None, None


def _user_data(f: BinaryIO, moov: Box) -> dict[str, str]:
    """The place in ``moov/udta``: QuickTime's text (c)xyz, else 3GPP's ``loci``."""
    udta = _child(f, moov, b"udta")
    if udta is None:
        return {}
    xyz = _child(f, udta, b"\xa9xyz")
    if xyz is not None:
        data = _payload(f, xyz)
        if len(data) >= 4:
            (length,) = struct.unpack_from(">H", data, 0)
            return {USER_LOCATION: data[4 : 4 + length].decode("utf-8", errors="replace")}
    loci = _child(f, udta, b"loci")
    return _loci(_payload(f, loci)) if loci is not None else {}


def _loci(data: bytes) -> dict[str, str]:
    """3GPP location: version and flags, language, a name, a role, then 16.16 numbers."""
    name_end = data.find(b"\x00", 6)
    if name_end < 0:
        return {}
    try:
        lon, lat = struct.unpack_from(">ii", data, name_end + 2)
    except struct.error:
        return {}
    return {USER_LOCATION: f"{lat / 65536:+.4f}{lon / 65536:+.4f}/"}


def _quicktime_keys(f: BinaryIO, moov: Box) -> dict[str, str]:
    """QuickTime keys and values (``mdta``), in ``moov/meta`` or ``moov/udta/meta``."""
    tags: dict[str, str] = {}
    udta = _child(f, moov, b"udta")
    for parent in (udta, moov):
        meta = _child(f, parent, b"meta") if parent is not None else None
        if meta is not None:
            tags.update(_meta_keys(f, meta))
    return tags


def _meta_keys(f: BinaryIO, meta: Box) -> dict[str, str]:
    head = _payload(f, Box(b"meta", meta.start, min(meta.end, meta.start + 12)))
    # In QuickTime files meta is a plain box; in MP4 it starts with version and flags.
    start = meta.start + 4 if head[8:12] == b"hdlr" or head[8:12] == b"keys" else meta.start
    inner = Box(b"meta", start, meta.end)
    keys_box, ilst = _child(f, inner, b"keys"), _child(f, inner, b"ilst")
    if keys_box is None or ilst is None:
        return {}
    keys = _keys(_payload(f, keys_box))
    tags: dict[str, str] = {}
    for item in boxes(f, ilst.start, ilst.end):
        index = int.from_bytes(item.kind, "big")
        data_box = _child(f, item, b"data")
        if not 1 <= index <= len(keys) or data_box is None:
            continue
        data = _payload(f, data_box)
        if len(data) >= 8 and int.from_bytes(data[1:4], "big") == 1:  # UTF-8 text
            tags[keys[index - 1]] = data[8:].decode("utf-8", errors="replace")
    return tags


def _keys(data: bytes) -> list[str]:
    try:
        (count,) = struct.unpack_from(">I", data, 4)
    except struct.error:
        return []
    keys: list[str] = []
    position = 8
    for _ in range(min(count, MAX_BOXES)):
        if position + 8 > len(data):
            break
        (size,) = struct.unpack_from(">I", data, position)
        if size < 8 or position + size > len(data):
            break
        keys.append(data[position + 8 : position + size].decode("utf-8", errors="replace"))
        position += size
    return keys


# HEIC photos


def read_still(path: Path) -> Still:
    """Shown size and EXIF block of a HEIC or HEIF photo's primary picture."""
    with path.open("rb") as f:
        try:
            return _still(f)
        except (IndexError, struct.error) as error:
            raise BoxError("a box is damaged") from error


def _still(f: BinaryIO) -> Still:
    meta = next((b for b in boxes(f, 0, _file_end(f)) if b.kind == b"meta"), None)
    if meta is None:
        raise BoxError("the photo has no item information")
    inner = Box(b"meta", meta.start + 4, meta.end)  # a full box: version and flags
    children = {b.kind: b for b in reversed(boxes(f, inner.start, inner.end))}
    primary = _primary_item(f, children.get(b"pitm"))
    width, height, rotated = _shown_size(f, children.get(b"iprp"), primary)
    exif = _exif(f, children)
    return Still(width, height, exif, rotated)


def _uint(data: bytes, at: int, size: int) -> int:
    if size == 0:
        return 0
    if at + size > len(data):
        raise BoxError("a box ends too early")
    return int.from_bytes(data[at : at + size], "big")


def _primary_item(f: BinaryIO, pitm: Box | None) -> int | None:
    if pitm is None:
        return None
    data = _payload(f, pitm)
    return _uint(data, 4, 2 if data[:1] == b"\x00" else 4)


def _shown_size(
    f: BinaryIO, iprp: Box | None, item: int | None
) -> tuple[int | None, int | None, bool]:
    if iprp is None or item is None:
        return None, None, False
    ipco = _child(f, iprp, b"ipco")
    if ipco is None:
        return None, None, False
    properties = boxes(f, ipco.start, ipco.end)
    width = height = None
    turns = 0
    rotated = False
    for prop in _properties_of(f, iprp, item):
        if not 1 <= prop <= len(properties):
            continue
        box = properties[prop - 1]
        if box.kind == b"ispe":
            data = _payload(f, box)
            width, height = _uint(data, 4, 4), _uint(data, 8, 4)
        elif box.kind == b"irot":
            turns = _uint(_payload(f, box), 0, 1) & 3
            rotated = True
    if width and height and turns in (1, 3):
        width, height = height, width
    return width or None, height or None, rotated


def _properties_of(f: BinaryIO, iprp: Box, item: int) -> list[int]:
    """1-based indexes into ``ipco`` of the properties associated with ``item``."""
    ipma = _child(f, iprp, b"ipma")
    if ipma is None:
        return []
    data = _payload(f, ipma)
    version, flags = data[0], _uint(data, 1, 3)
    count = _uint(data, 4, 4)
    position = 8
    id_size = 2 if version < 1 else 4
    entry_size = 2 if flags & 1 else 1
    for _ in range(min(count, MAX_BOXES)):
        item_id = _uint(data, position, id_size)
        position += id_size
        associations = _uint(data, position, 1)
        position += 1
        found = []
        for _ in range(associations):
            value = _uint(data, position, entry_size)
            position += entry_size
            found.append(value & (0x7FFF if entry_size == 2 else 0x7F))
        if item_id == item:
            return found
    return []


def _exif(f: BinaryIO, children: dict[bytes, Box]) -> bytes | None:
    exif_item = _exif_item(f, children.get(b"iinf"))
    iloc = children.get(b"iloc")
    if exif_item is None or iloc is None:
        return None
    location = _item_location(_payload(f, iloc), exif_item)
    if location is None:
        return None
    method, offset, length = location
    if method == 1:  # inside the meta box's idat
        idat = children.get(b"idat")
        if idat is None:
            return None
        offset += idat.start
    elif method != 0:
        return None
    if not 4 < length <= MAX_EXIF:
        return None
    f.seek(offset)
    data = f.read(length)
    # A 4-byte offset to the TIFF header comes first.
    skip = 4 + _uint(data, 0, 4)
    return data[skip:] if skip < len(data) else None


def _exif_item(f: BinaryIO, iinf: Box | None) -> int | None:
    if iinf is None:
        return None
    version = _payload(f, Box(b"iinf", iinf.start, min(iinf.end, iinf.start + 1)))[:1]
    start = iinf.start + (6 if version == b"\x00" else 8)
    for infe in boxes(f, start, iinf.end):
        if infe.kind != b"infe":
            continue
        data = _payload(f, infe)
        if data[0] >= 3:
            item, kind = _uint(data, 4, 4), data[10:14]
        elif data[0] == 2:
            item, kind = _uint(data, 4, 2), data[8:12]
        else:
            continue
        if kind == b"Exif":
            return item
    return None


def _item_location(data: bytes, wanted: int) -> tuple[int, int, int] | None:
    """Construction method, offset and length of an item's first extent (``iloc``)."""
    version = data[0]
    offset_size, length_size = data[4] >> 4, data[4] & 15
    base_size = data[5] >> 4
    index_size = data[5] & 15 if version in (1, 2) else 0
    id_size = 2 if version < 2 else 4
    count = _uint(data, 6, id_size)
    position = 6 + id_size
    for _ in range(min(count, MAX_BOXES)):
        item = _uint(data, position, id_size)
        position += id_size
        method = 0
        if version in (1, 2):
            method = _uint(data, position, 2) & 15
            position += 2
        position += 2  # data reference index
        base = _uint(data, position, base_size)
        position += base_size
        extents = _uint(data, position, 2)
        position += 2
        first: tuple[int, int] | None = None
        for _ in range(extents):
            position += index_size
            offset = _uint(data, position, offset_size)
            position += offset_size
            length = _uint(data, position, length_size)
            position += length_size
            first = first or (offset, length)
        if item == wanted and first is not None and extents == 1:
            return method, base + first[0], first[1]
    return None
