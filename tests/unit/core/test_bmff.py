# SPDX-License-Identifier: Apache-2.0
"""Reading MP4, MOV and HEIC boxes with no outside tool."""

from __future__ import annotations

import contextlib
import io
import struct
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import ExifTags, Image

from icedepot.core import bmff
from tests import box_fixtures as boxes
from tests.media_fixtures import photo, video

TAKEN = datetime(2019, 7, 14, 9, 12, 33, tzinfo=UTC)


def exif_of(still: bmff.Still) -> Image.Exif:
    exif = Image.Exif()
    assert still.exif is not None
    exif.load(still.exif)
    return exif


# --- Box walking ---------------------------------------------------------------


def test_boxes_with_64_bit_and_open_ended_sizes() -> None:
    data = (
        boxes.box(b"ftyp", b"isom")
        + struct.pack(">I4sQ", 1, b"free", 16 + 4)
        + b"abcd"
        + struct.pack(">I4s", 0, b"mdat")
        + b"rest of the file"
    )
    found = bmff.boxes(io.BytesIO(data), 0, len(data))
    assert [b.kind for b in found] == [b"ftyp", b"free", b"mdat"]
    assert found[1].end - found[1].start == 4
    assert found[2].end == len(data)


@pytest.mark.parametrize(
    "data",
    [
        struct.pack(">I4s", 4, b"free"),  # smaller than its own header
        struct.pack(">I4s", 64, b"free"),  # longer than the file
        struct.pack(">I4s", 1, b"free") + b"\x00\x00",  # 64-bit size cut short
    ],
)
def test_boxes_stop_at_one_that_does_not_fit(data: bytes) -> None:
    good = boxes.box(b"ftyp", b"isom")
    assert [b.kind for b in bmff.boxes(io.BytesIO(good + data), 0, len(good + data))] == [b"ftyp"]


def test_box_count_is_limited() -> None:
    data = boxes.box(b"free") * (bmff.MAX_BOXES + 10)
    assert len(bmff.boxes(io.BytesIO(data), 0, len(data))) == bmff.MAX_BOXES


# --- Videos --------------------------------------------------------------------


def test_movie_from_ffmpeg(tmp_path: Path) -> None:
    movie = bmff.read_movie(
        video(tmp_path / "clip.mp4", (320, 240), 2, created="2019-07-14T09:12:33Z")
    )
    assert movie.duration_s == pytest.approx(2.0)
    assert (movie.width, movie.height) == (320, 240)
    assert movie.created == TAKEN


@pytest.mark.parametrize(
    ("matrix", "shown"),
    [
        (boxes.UPRIGHT, (1920, 1080)),
        (boxes.QUARTER_TURN, (1080, 1920)),
        (boxes.HALF_TURN, (1920, 1080)),
    ],
)
def test_turned_video_is_shown_upright(
    tmp_path: Path, matrix: tuple[int, ...], shown: tuple[int, int]
) -> None:
    movie = bmff.read_movie(boxes.movie(tmp_path / "x.mov", matrix=matrix))
    assert (movie.width, movie.height) == shown


def test_64_bit_headers_and_movie_before_the_data(tmp_path: Path) -> None:
    path = boxes.movie(tmp_path / "x.mp4", created=TAKEN, seconds=7.5, version=1, moov_last=False)
    movie = bmff.read_movie(path)
    assert movie.created == TAKEN
    assert movie.duration_s == pytest.approx(7.5)
    assert (movie.width, movie.height) == (1920, 1080)


def test_quicktime_keys_in_user_data(tmp_path: Path) -> None:
    meta = boxes.quicktime_meta({bmff.MAKE: "Apple", bmff.MODEL: "iPhone 12"})
    movie = bmff.read_movie(boxes.movie(tmp_path / "x.mov", extra=boxes.box(b"udta", meta)))
    assert movie.tags == {bmff.MAKE: "Apple", bmff.MODEL: "iPhone 12"}


def test_place_from_3gpp_location(tmp_path: Path) -> None:
    extra = boxes.box(b"udta", boxes.loci(-33.8667, 151.2))
    movie = bmff.read_movie(boxes.movie(tmp_path / "x.mp4", extra=extra))
    assert movie.tags == {bmff.USER_LOCATION: "-33.8667+151.2000/"}


def test_quicktime_place_comes_before_3gpp(tmp_path: Path) -> None:
    extra = boxes.box(b"udta", boxes.xyz("+01.0000+002.0000/") + boxes.loci(3, 4))
    movie = bmff.read_movie(boxes.movie(tmp_path / "x.mov", extra=extra))
    assert movie.tags == {bmff.USER_LOCATION: "+01.0000+002.0000/"}


def test_tags_that_are_not_text_or_unknown_are_skipped(tmp_path: Path) -> None:
    keys = struct.pack(">I", 1) + struct.pack(">I", 8 + 4) + b"mdtamake"
    items = (
        boxes.box(struct.pack(">I", 1), boxes.box(b"data", struct.pack(">II", 21, 0) + b"\x01"))
        + boxes.box(struct.pack(">I", 9), boxes.box(b"data", struct.pack(">II", 1, 0) + b"x"))
        + boxes.box(struct.pack(">I", 1))
    )
    meta = boxes.box(b"meta", boxes.full(b"keys", keys) + boxes.box(b"ilst", items))
    movie = bmff.read_movie(boxes.movie(tmp_path / "x.mov", extra=meta))
    assert movie.tags == {}


def test_video_without_a_picture_track(tmp_path: Path) -> None:
    path = tmp_path / "x.m4a"
    moov = boxes.box(b"moov", boxes.mvhd(TAKEN, 4) + boxes.track(b"soun", 0, 0))
    path.write_bytes(boxes.box(b"ftyp", b"M4A ") + moov)
    movie = bmff.read_movie(path)
    assert (movie.width, movie.height) == (None, None)
    assert movie.duration_s == pytest.approx(4)


def test_header_date_past_the_year_9999_is_unknown(tmp_path: Path) -> None:
    path = tmp_path / "x.mov"
    times = struct.pack(">QQIQ", 2**63, 2**63, 1000, 4000)
    header = boxes.full(b"mvhd", times + bytes(80), version=1)
    moov = boxes.box(b"moov", header + boxes.track(b"vide", 640, 480))
    path.write_bytes(boxes.box(b"ftyp", b"qt  ") + moov)
    movie = bmff.read_movie(path)
    assert movie.created is None
    assert movie.duration_s == pytest.approx(4)
    assert (movie.width, movie.height) == (640, 480)


def test_file_with_no_movie_header(tmp_path: Path) -> None:
    path = tmp_path / "x.mov"
    path.write_bytes(boxes.box(b"ftyp", b"qt  ") + boxes.box(b"mdat", b"data"))
    with pytest.raises(bmff.BoxError, match="no movie header"):
        bmff.read_movie(path)


def test_oversized_header_box_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.mov"
    huge = boxes.box(b"mvhd", bytes(bmff.MAX_SMALL_BOX + 1))
    path.write_bytes(boxes.box(b"moov", huge))
    with pytest.raises(bmff.BoxError, match="too large"):
        bmff.read_movie(path)


def test_every_cut_of_a_video_is_read_or_refused(tmp_path: Path) -> None:
    tags = {bmff.CREATION_DATE: "2019-07-14T16:12:33+0700", bmff.LOCATION: "+07.89+098.39/"}
    whole = boxes.movie(
        tmp_path / "whole.mov", created=TAKEN, extra=boxes.quicktime_meta(tags)
    ).read_bytes()
    cut = tmp_path / "cut.mov"
    for length in range(len(whole)):
        cut.write_bytes(whole[:length])
        with contextlib.suppress(bmff.BoxError):
            bmff.read_movie(cut)


def test_every_damaged_byte_of_a_video_is_read_or_refused(tmp_path: Path) -> None:
    tags = {bmff.MAKE: "Apple"}
    extra = boxes.quicktime_meta(tags) + boxes.box(b"udta", boxes.loci(1, 2))
    whole = boxes.movie(tmp_path / "whole.mov", extra=extra).read_bytes()
    damaged = tmp_path / "damaged.mov"
    for at in range(len(whole)):
        for value in (0x00, 0xFF):
            damaged.write_bytes(whole[:at] + bytes([value]) + whole[at + 1 :])
            with contextlib.suppress(bmff.BoxError):
                bmff.read_movie(damaged)


# --- HEIC photos ---------------------------------------------------------------


def test_still_from_pillow_heif(tmp_path: Path) -> None:
    path = photo(
        tmp_path / "a.heic", (400, 300), taken="2019:07:14 16:12:33", camera=("Apple", "iPhone")
    )
    still = bmff.read_still(path)
    assert (still.width, still.height) == (400, 300)
    exif = exif_of(still)
    assert exif[ExifTags.Base.Make] == "Apple"
    assert exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] == "2019:07:14 16:12:33"


@pytest.mark.parametrize(
    ("turns", "shown"), [(0, (4032, 3024)), (1, (3024, 4032)), (2, (4032, 3024)), (3, (3024, 4032))]
)
def test_rotation_box_turns_the_size(tmp_path: Path, turns: int, shown: tuple[int, int]) -> None:
    still = bmff.read_still(boxes.still(tmp_path / "a.heic", turns=turns))
    assert (still.width, still.height) == shown
    assert still.rotated
    assert still.exif is None


@pytest.mark.parametrize("in_idat", [False, True])
def test_exif_in_the_data_or_inside_the_item_boxes(tmp_path: Path, in_idat: bool) -> None:
    exif = boxes.exif_block(taken="2019:07:14 16:12:33", offset="+07:00")
    still = bmff.read_still(boxes.still(tmp_path / "a.heic", exif=exif, in_idat=in_idat))
    details = exif_of(still).get_ifd(ExifTags.IFD.Exif)
    assert details[ExifTags.Base.OffsetTimeOriginal] == "+07:00"


def test_photo_with_no_item_information(tmp_path: Path) -> None:
    path = tmp_path / "a.heic"
    path.write_bytes(boxes.box(b"ftyp", b"heic") + boxes.box(b"mdat"))
    with pytest.raises(bmff.BoxError, match="no item information"):
        bmff.read_still(path)


def test_photo_with_empty_item_boxes(tmp_path: Path) -> None:
    path = tmp_path / "a.heic"
    path.write_bytes(boxes.box(b"ftyp", b"heic") + boxes.full(b"meta"))
    assert bmff.read_still(path) == bmff.Still()


def test_every_cut_of_a_photo_is_read_or_refused(tmp_path: Path) -> None:
    exif = boxes.exif_block(taken="2019:07:14 16:12:33")
    for in_idat in (False, True):
        whole = boxes.still(
            tmp_path / "whole.heic", turns=1, exif=exif, in_idat=in_idat
        ).read_bytes()
        cut = tmp_path / "cut.heic"
        for length in range(len(whole)):
            cut.write_bytes(whole[:length])
            with contextlib.suppress(bmff.BoxError):
                bmff.read_still(cut)


def test_every_damaged_byte_of_a_photo_is_read_or_refused(tmp_path: Path) -> None:
    exif = boxes.exif_block(taken="2019:07:14 16:12:33")
    for in_idat in (False, True):
        whole = boxes.still(
            tmp_path / "whole.heic", turns=1, exif=exif, in_idat=in_idat
        ).read_bytes()
        damaged = tmp_path / "damaged.heic"
        for at in range(len(whole)):
            for value in (0x00, 0x03, 0xFF):
                damaged.write_bytes(whole[:at] + bytes([value]) + whole[at + 1 :])
                with contextlib.suppress(bmff.BoxError):
                    bmff.read_still(damaged)
