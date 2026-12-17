# SPDX-License-Identifier: Apache-2.0
"""MP4, MOV and HEIC files built box by box for tests: no real video or photo is stored."""

from __future__ import annotations

import struct
from datetime import UTC, datetime
from pathlib import Path

from PIL import ExifTags, Image

EPOCH_1904 = datetime(1904, 1, 1, tzinfo=UTC)
ONE = 0x10000  # 1.0 in 16.16 fixed point

UPRIGHT = (ONE, 0, 0, 0, ONE, 0, 0, 0, 0x40000000)
QUARTER_TURN = (0, ONE, 0, -ONE, 0, 0, 0, 0, 0x40000000)
HALF_TURN = (-ONE, 0, 0, 0, -ONE, 0, 0, 0, 0x40000000)


def box(kind: bytes, payload: bytes = b"") -> bytes:
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def full(kind: bytes, payload: bytes = b"", version: int = 0, flags: int = 0) -> bytes:
    return box(kind, bytes([version]) + flags.to_bytes(3, "big") + payload)


def mvhd(created: datetime | None, seconds: float, *, version: int = 0) -> bytes:
    stamp = int((created - EPOCH_1904).total_seconds()) if created else 0
    scale = 1000
    length = int(seconds * scale)
    if version == 1:
        times = struct.pack(">QQIQ", stamp, stamp, scale, length)
    else:
        times = struct.pack(">IIII", stamp, stamp, scale, length)
    return full(b"mvhd", times + bytes(80), version=version)


def tkhd(width: int, height: int, matrix: tuple[int, ...] = UPRIGHT, *, version: int = 0) -> bytes:
    if version == 1:
        head = struct.pack(">QQIIQ", 0, 0, 1, 0, 0)
    else:
        head = struct.pack(">IIIII", 0, 0, 1, 0, 0)
    middle = bytes(16)
    return full(
        b"tkhd",
        head + middle + struct.pack(">9i", *matrix) + struct.pack(">II", width << 16, height << 16),
        version=version,
    )


def track(handler: bytes, width: int, height: int, **kwargs: object) -> bytes:
    hdlr = full(b"hdlr", bytes(4) + handler + bytes(12) + b"\x00")
    return box(b"trak", tkhd(width, height, **kwargs) + box(b"mdia", hdlr))  # type: ignore[arg-type]


def quicktime_meta(tags: dict[str, str], *, full_box: bool = False) -> bytes:
    """moov/meta with keys and values (mdta), as phones write them."""
    names = list(tags)
    keys = struct.pack(">I", len(names)) + b"".join(
        struct.pack(">I", 8 + len(name.encode())) + b"mdta" + name.encode() for name in names
    )
    items = b"".join(
        box(
            struct.pack(">I", index),
            box(b"data", struct.pack(">II", 1, 0) + tags[name].encode()),
        )
        for index, name in enumerate(names, start=1)
    )
    hdlr = full(b"hdlr", bytes(4) + b"mdta" + bytes(12) + b"\x00")
    children = hdlr + full(b"keys", keys) + box(b"ilst", items)
    return box(b"meta", (bytes(4) if full_box else b"") + children)


def xyz(text: str) -> bytes:
    data = text.encode()
    return box(b"\xa9xyz", struct.pack(">HH", len(data), 0x15C7) + data)


def loci(lat: float, lon: float) -> bytes:
    fixed = struct.pack(">iii", round(lon * ONE), round(lat * ONE), 0)
    return full(b"loci", struct.pack(">H", 0x15C7) + b"Home\x00" + b"\x00" + fixed + b"\x00\x00")


def movie(
    path: Path,
    *,
    created: datetime | None = None,
    seconds: float = 3,
    size: tuple[int, int] = (1920, 1080),
    matrix: tuple[int, ...] = UPRIGHT,
    extra: bytes = b"",
    version: int = 0,
    moov_last: bool = True,
) -> Path:
    """A video file with no media data, only the boxes IceDepot reads."""
    moov = box(
        b"moov",
        mvhd(created, seconds, version=version)
        + track(b"soun", 0, 0)
        + track(b"vide", *size, matrix=matrix, version=version)
        + extra,
    )
    parts = [box(b"ftyp", b"qt  " + bytes(4) + b"qt  "), box(b"mdat", bytes(64))]
    parts.insert(len(parts) if moov_last else 1, moov)
    path.write_bytes(b"".join(parts))
    return path


def exif_block(
    *, taken: str | None = None, offset: str | None = None, camera: tuple[str, str] | None = None
) -> bytes:
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 1
    if camera is not None:
        exif[ExifTags.Base.Make], exif[ExifTags.Base.Model] = camera
    details = exif.get_ifd(ExifTags.IFD.Exif)
    if taken is not None:
        details[ExifTags.Base.DateTimeOriginal] = taken
    if offset is not None:
        details[ExifTags.Base.OffsetTimeOriginal] = offset
    data = exif.tobytes()  # starts with "Exif\0\0"
    return struct.pack(">I", 6) + data


def still(
    path: Path,
    size: tuple[int, int] = (4032, 3024),
    *,
    turns: int = 0,
    exif: bytes | None = None,
    in_idat: bool = False,
) -> Path:
    """A HEIC file with no picture data: the item boxes, the size, a rotation and EXIF."""

    def meta(exif_at: int) -> bytes:
        infos = full(b"infe", struct.pack(">HH", 1, 0) + b"hvc1" + b"\x00", version=2)
        locations = [struct.pack(">HHHII", 1, 0, 1, 0, 0)]
        if exif is not None:
            infos += full(b"infe", struct.pack(">HH", 2, 0) + b"Exif" + b"\x00", version=2)
        count = 2 if exif is not None else 1
        if in_idat:
            # Version 1: construction method 1 (inside idat), offsets of 4 bytes.
            entries = struct.pack(">HHHHII", 1, 0, 0, 1, 0, 0)
            if exif is not None:
                entries += struct.pack(">HHHHII", 2, 1, 0, 1, 0, len(exif))
            iloc = full(b"iloc", bytes([0x44, 0x00]) + struct.pack(">H", count) + entries, 1)
        else:
            entries = locations[0]
            if exif is not None:
                entries += struct.pack(">HHHII", 2, 0, 1, exif_at, len(exif))
            iloc = full(b"iloc", bytes([0x44, 0x00]) + struct.pack(">H", count) + entries)
        properties = full(b"ispe", struct.pack(">II", *size)) + box(b"irot", bytes([turns]))
        associations = full(b"ipma", struct.pack(">IHB", 1, 1, 2) + bytes([0x81, 0x02]))
        children = (
            full(b"hdlr", bytes(4) + b"pict" + bytes(12) + b"\x00")
            + full(b"pitm", struct.pack(">H", 1))
            + full(b"iinf", struct.pack(">H", count) + infos)
            + iloc
            + box(b"iprp", box(b"ipco", properties) + associations)
        )
        if in_idat and exif is not None:
            children += box(b"idat", exif)
        return full(b"meta", children)

    ftyp = box(b"ftyp", b"heic" + bytes(4) + b"mif1heic")
    first = meta(0)
    exif_at = len(ftyp) + len(first) + 8
    data = ftyp + meta(exif_at) + box(b"mdat", (exif or b"") if not in_idat else b"")
    path.write_bytes(data)
    return path
