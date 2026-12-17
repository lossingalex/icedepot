# SPDX-License-Identifier: Apache-2.0
"""Thumbnails and media metadata: specs/thumbnails. Generated pictures and videos only."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import pytest
from PIL import ExifTags, Image

from icedepot.core import media
from tests.media_fixtures import photo, video


def prepare(path: Path, **extra: Any) -> media.Prepared:
    info = path.stat()
    return media.prepare(path, size=info.st_size, mtime_ns=info.st_mtime_ns, **extra)


def picture(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


def files_in(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir() if p.is_file()}


def test_kind_by_extension() -> None:
    assert media.kind_of("IMG_4821.HEIC") == media.PHOTO
    assert media.kind_of("a/b.Jpeg") == media.PHOTO
    assert media.kind_of("scan.tif") == media.PHOTO
    assert media.kind_of("clip.MOV") == media.VIDEO
    assert media.kind_of("film.m4v") == media.VIDEO
    assert media.kind_of("notes.pdf") == media.OTHER
    assert media.kind_of("README") == media.OTHER


def test_other_files_get_nothing(tmp_path: Path) -> None:
    path = tmp_path / "notes.pdf"
    path.write_bytes(b"%PDF-1.4")
    assert prepare(path) == media.Prepared(media=None)


# --- Photos -------------------------------------------------------------------


def test_portrait_photo_is_turned_upright_without_exif(tmp_path: Path) -> None:
    path = photo(tmp_path / "IMG_1.jpg", (800, 600), orientation=6, taken="2019:07:14 16:12:33")
    prepared = prepare(path)
    assert prepared.problem == ""
    assert prepared.media is not None
    assert (prepared.media.width, prepared.media.height) == (600, 800)
    thumb = picture(prepared.thumbnails[media.GRID])
    assert thumb.format == "WEBP"
    assert thumb.size == (192, 256)
    assert "exif" not in thumb.info
    assert not thumb.getexif()


def test_heic_photo(tmp_path: Path) -> None:
    path = photo(tmp_path / "IMG_2.HEIC", (300, 400), taken="2019:07:14 16:12:33", offset="+07:00")
    prepared = prepare(path)
    assert prepared.problem == ""
    assert prepared.media is not None
    assert prepared.media.captured_at == "2019-07-14T16:12:33+07:00"
    assert picture(prepared.thumbnails[media.GRID]).size == (192, 256)


def test_exif_date_with_offset_camera_lens_and_gps(tmp_path: Path) -> None:
    path = photo(
        tmp_path / "a.jpg",
        taken="2019:07:14 16:12:33",
        offset="+07:00",
        camera=("Apple", "iPhone 12"),
        lens="iPhone 12 back camera 4.2mm f/1.6",
        gps=((7.0, 53.0, 24.0), "N", (98.0, 23.0, 52.8), "E"),
    )
    found = prepare(path).media
    assert found is not None
    assert found.kind == media.PHOTO
    assert found.captured_at == "2019-07-14T16:12:33+07:00"
    assert found.captured_from == media.FROM_EXIF
    assert found.own_capture_date == "2019-07-14T16:12:33+07:00"
    assert found.camera == "Apple iPhone 12"
    assert found.lens == "iPhone 12 back camera 4.2mm f/1.6"
    assert found.lat == pytest.approx(7.89)
    assert found.lon == pytest.approx(98.398)
    assert (found.width, found.height) == (400, 300)


def test_southern_and_western_positions_are_negative(tmp_path: Path) -> None:
    path = photo(tmp_path / "a.jpg", gps=((33.0, 52.0, 0.0), "S", (151.0, 12.0, 0.0), "W"))
    found = prepare(path).media
    assert found is not None
    assert found.lat == pytest.approx(-33.866667)
    assert found.lon == pytest.approx(-151.2)


def test_model_that_names_the_maker_is_not_doubled(tmp_path: Path) -> None:
    found = prepare(photo(tmp_path / "a.jpg", camera=("Canon", "Canon EOS 5D"))).media
    assert found is not None
    assert found.camera == "Canon EOS 5D"


def test_plain_exif_date_without_offset(tmp_path: Path) -> None:
    found = prepare(photo(tmp_path / "a.tiff", plain_date="2015:01:02 03:04:05")).media
    assert found is not None
    assert found.captured_at == "2015-01-02T03:04:05"
    assert found.captured_from == media.FROM_EXIF


@pytest.mark.parametrize(
    "taken", ["0000:00:00 00:00:00", "1850:01:01 00:00:00", "2999:01:01 00:00:00", "nonsense"]
)
def test_unusable_dates_fall_back_to_the_file_date(tmp_path: Path, taken: str) -> None:
    path = photo(tmp_path / "a.jpg", taken=taken, offset="+99:00")
    found = prepare(path).media
    assert found is not None
    assert found.captured_from == media.FROM_FILE
    assert found.own_capture_date is None


def test_bad_offset_is_left_out(tmp_path: Path) -> None:
    found = prepare(photo(tmp_path / "a.jpg", taken="2019:07:14 16:12:33", offset="+99:00")).media
    assert found is not None
    assert found.captured_at == "2019-07-14T16:12:33"


def test_png_without_exif_uses_the_file_date(tmp_path: Path) -> None:
    path = photo(tmp_path / "screen.png", (100, 50))
    moment = datetime(2020, 1, 2, 3, 4, 5, tzinfo=UTC).timestamp()
    os.utime(path, (moment, moment))
    local = datetime.fromtimestamp(moment).astimezone().isoformat()
    prepared = prepare(path)
    assert prepared.media == media.Media(
        kind=media.PHOTO,
        captured_at=local,
        captured_from=media.FROM_FILE,
        width=100,
        height=50,
    )
    assert prepared.media.as_dict() == {
        "kind": "photo",
        "captured_at": local,
        "captured_from": "file",
        "width": 100,
        "height": 50,
    }
    assert picture(prepared.thumbnails[media.GRID]).size == (100, 50)


def test_damaged_photo_gets_a_reason(tmp_path: Path) -> None:
    path = tmp_path / "broken.jpg"
    path.write_bytes(b"not a picture")
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem.startswith("the picture cannot be read")
    assert prepared.media is not None
    assert prepared.media.captured_from == media.FROM_FILE


def test_very_large_picture_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = photo(tmp_path / "a.png", (400, 300))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem == "the picture is too large to make a thumbnail safely"


def test_picture_over_the_safe_size_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Pillow only warns between its limit and twice its limit: that is too large too.
    path = photo(tmp_path / "a.png", (50, 30))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem == media.TOO_LARGE
    assert prepared.media is not None
    assert (prepared.media.width, prepared.media.height) == (50, 30)


def test_large_jpeg_is_read_at_a_reduced_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = photo(tmp_path / "a.jpg", (50, 30))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    prepared = prepare(path)
    monkeypatch.undo()
    assert prepared.problem == ""
    assert picture(prepared.thumbnails[media.GRID]).size == (50, 30)


def test_16_bit_grey_png_keeps_its_tones(tmp_path: Path) -> None:
    path = tmp_path / "scan.png"
    image = Image.new("I;16", (64, 32))
    for x in range(64):
        for y in range(32):
            image.putpixel((x, y), x * 1000)
    image.save(path)
    thumb = picture(prepare(path).thumbnails[media.GRID]).convert("RGB")
    dark, light = thumb.getpixel((1, 16)), thumb.getpixel((62, 16))
    assert isinstance(dark, tuple) and isinstance(light, tuple)
    assert dark[0] < 20
    assert 200 < light[0] < 255


def test_palette_png_keeps_its_transparency(tmp_path: Path) -> None:
    path = tmp_path / "icon.png"
    image = Image.new("P", (40, 40), 0)
    image.putpalette([255, 0, 0, 0, 255, 0])
    image.paste(1, (20, 0, 40, 40))
    image.save(path, transparency=0)
    thumb = picture(prepare(path).thumbnails[media.GRID])
    assert thumb.mode == "RGBA"
    clear, solid = thumb.getpixel((2, 20)), thumb.getpixel((37, 20))
    assert isinstance(clear, tuple) and isinstance(solid, tuple)
    assert clear[3] == 0
    assert solid[3] == 255


def test_heic_with_phone_orientation_is_upright(tmp_path: Path) -> None:
    # Like a phone's HEIC: stored landscape, turned by its orientation (6: 90 degrees).
    from pillow_heif import register_heif_opener

    register_heif_opener()
    path = tmp_path / "IMG_4.HEIC"
    image = Image.new("RGB", (400, 300), (220, 30, 30))
    image.paste((30, 30, 220), (0, 0, 200, 300))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    image.save(path, exif=exif.tobytes())
    prepared = prepare(path)
    assert prepared.problem == ""
    assert prepared.media is not None
    assert (prepared.media.width, prepared.media.height) == (300, 400)
    thumb = picture(prepared.thumbnails[media.GRID]).convert("RGB")
    assert thumb.size == (192, 256)
    top, bottom = thumb.getpixel((96, 20)), thumb.getpixel((96, 236))
    assert isinstance(top, tuple) and isinstance(bottom, tuple)
    assert top[2] > 150 > top[0]  # the left (blue) half is now on top
    assert bottom[0] > 150 > bottom[2]


def test_changed_file_gets_nothing(tmp_path: Path) -> None:
    path = photo(tmp_path / "a.jpg")
    info = path.stat()
    prepared = media.prepare(path, size=info.st_size, mtime_ns=info.st_mtime_ns + 1)
    assert prepared.media is None
    assert prepared.problem == "the file changed since it was hashed"


def test_file_changed_while_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = photo(tmp_path / "a.jpg")
    info = path.stat()
    real = media._photo

    def and_touch(target: Path) -> Any:
        found = real(target)
        path.write_bytes(b"edited")
        return found

    monkeypatch.setattr(media, "_photo", and_touch)
    prepared = media.prepare(path, size=info.st_size, mtime_ns=info.st_mtime_ns)
    assert prepared.media is None
    assert prepared.problem == "the file changed while its thumbnail was made"


def test_missing_file_gets_nothing(tmp_path: Path) -> None:
    prepared = media.prepare(tmp_path / "gone.jpg", size=1, mtime_ns=1)
    assert prepared.media is None


def test_only_reads_the_folder(tmp_path: Path) -> None:
    photo(tmp_path / "a.jpg", orientation=6)
    video(tmp_path / "v.mp4", (320, 240), 1)
    before = files_in(tmp_path)
    for path in sorted(tmp_path.iterdir()):
        prepare(path)
    assert files_in(tmp_path) == before


# --- Videos -------------------------------------------------------------------


def test_video_poster_thumbnail_and_metadata(tmp_path: Path) -> None:
    path = video(tmp_path / "clip.mp4", (1920, 1080), 3, created="2019-07-14T09:12:33Z")
    prepared = prepare(path)
    assert prepared.problem == ""
    assert picture(prepared.thumbnails[media.POSTER]).size == (640, 360)
    assert picture(prepared.thumbnails[media.GRID]).size == (256, 144)
    found = prepared.media
    assert found is not None
    assert found.kind == media.VIDEO
    assert found.captured_at == "2019-07-14T09:12:33Z"
    assert found.captured_from == media.FROM_VIDEO
    assert found.duration_s == pytest.approx(3.0)
    assert (found.width, found.height) == (1920, 1080)


def test_short_video_uses_its_first_frame(tmp_path: Path) -> None:
    prepared = prepare(video(tmp_path / "short.MOV", (320, 240), 1))
    assert prepared.problem == ""
    assert picture(prepared.thumbnails[media.POSTER]).size == (320, 240)
    assert prepared.media is not None
    assert prepared.media.captured_from == media.FROM_FILE


def test_ffmpeg_not_available(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing() -> str:
        raise RuntimeError("No ffmpeg exe could be found")

    monkeypatch.setattr(imageio_ffmpeg, "get_ffmpeg_exe", missing)
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem == "ffmpeg is not available (No ffmpeg exe could be found)"
    assert prepared.media is not None
    assert prepared.media.kind == media.VIDEO
    assert prepared.media.captured_from == media.FROM_FILE


def test_ffmpeg_cannot_be_started(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, ffmpeg=lambda: str(tmp_path / "no-such-program"))
    assert prepared.problem.startswith("ffmpeg could not be started")


def test_ffmpeg_too_slow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(*args: Any, **kwargs: Any) -> Any:
        raise subprocess.TimeoutExpired("ffmpeg", media.FFMPEG_TIMEOUT_S)

    monkeypatch.setattr(media.subprocess, "run", slow)
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, ffmpeg=lambda: "ffmpeg")
    assert prepared.problem == "ffmpeg took longer than 120 seconds"


def test_ffmpeg_command_allows_local_files_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[list[str]] = []

    def record(command: list[str], **kwargs: Any) -> Any:
        seen.append(command)
        return subprocess.CompletedProcess(command, 1, b"", b"")

    monkeypatch.setattr(media.subprocess, "run", record)
    path = tmp_path / "http:clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, ffmpeg=lambda: "ffmpeg")
    assert prepared.problem == "ffmpeg found no picture in the video"
    command = seen[0]
    assert command[command.index("-protocol_whitelist") + 1] == "file,pipe"
    assert command[command.index("-i") + 1] == f"file:{path.resolve()}"
    assert command[-1] == "pipe:1"


def test_unreadable_video_frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def garbage(command: list[str], **kwargs: Any) -> Any:
        return subprocess.CompletedProcess(command, 0, b"not a png", b"")

    monkeypatch.setattr(media.subprocess, "run", garbage)
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, ffmpeg=lambda: "ffmpeg")
    assert prepared.problem.startswith("the video frame cannot be read")


def test_damaged_video(tmp_path: Path) -> None:
    path = tmp_path / "clip.mov"
    path.write_bytes(b"not a video at all")
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem == "ffmpeg found no picture in the video"


IPHONE = """\
Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'file:/tmp/IMG_0001.MOV':
  Metadata:
    major_brand     : qt
    creation_time   : 2019-07-14T09:12:33.000000Z
    com.apple.quicktime.location.ISO6709: +07.8900+098.3980+005.000/
    com.apple.quicktime.make: Apple
    com.apple.quicktime.model: iPhone 12
    com.apple.quicktime.creationdate: 2019-07-14T16:12:33+0700
  Duration: 00:01:02.50, start: 0.000000, bitrate: 15000 kb/s
  Stream #0:0[0x1](und): Video: hevc (Main) (hvc1 / 0x31637668), yuv420p(tv, bt709), \
1920x1080, 14000 kb/s, 30 fps (default)
    Metadata:
      creation_time   : 2019-07-14T09:12:34.000000Z
    Side data:
      displaymatrix: rotation of -90.00 degrees
Stream mapping:
Output #0, image2pipe, to 'pipe:1':
  Metadata:
    creation_time   : 2030-01-01T00:00:00.000000Z
"""


def test_parse_iphone_video() -> None:
    found = media.parse_ffmpeg(IPHONE)
    assert found.captured_at == "2019-07-14T16:12:33+07:00"
    assert found.captured_from == media.FROM_VIDEO
    assert found.duration_s == pytest.approx(62.5)
    assert (found.width, found.height) == (1080, 1920)
    assert found.camera == "Apple iPhone 12"
    assert (found.lat, found.lon) == (7.89, 98.398)


def test_parse_plain_video() -> None:
    text = (
        "Input #0, mov, from 'file:/x.mp4':\n"
        "  Metadata:\n"
        "    creation_time   : 2019-07-14T09:12:33.000000Z\n"
        "    location        : -33.8667+151.2000/\n"
        "    rotate          : 180\n"
        "  Duration: 00:00:10.05, start: 0.0\n"
        "  Stream #0:0: Video: h264, yuv420p, 1280x720 [SAR 1:1 DAR 16:9], 25 fps\n"
    )
    found = media.parse_ffmpeg(text)
    assert found.captured_at == "2019-07-14T09:12:33Z"
    assert (found.width, found.height) == (1280, 720)
    assert (found.lat, found.lon) == (-33.8667, 151.2)
    assert found.camera is None


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("    creation_time   : not a date\n", None),
        ("    creation_time   : 1904-01-01T00:00:00.000000Z\n", "1904-01-01T00:00:00Z"),
        ("    creation_time   : 1850-01-01T00:00:00Z\n", None),
        ("    creation_time   : 2019-07-14T09:12:33\n", "2019-07-14T09:12:33"),
    ],
)
def test_parse_video_dates(line: str, expected: str | None) -> None:
    assert media.parse_ffmpeg("  Metadata:\n" + line).captured_at == expected


def test_parse_ignores_bad_positions() -> None:
    found = media.parse_ffmpeg("    location        : +95.0000+200.0000/\n")
    assert (found.lat, found.lon) == (None, None)


def test_parse_empty_output() -> None:
    assert media.parse_ffmpeg("") == media.Media(kind=media.VIDEO)


def test_file_date_in_a_time_zone() -> None:
    moment = int(datetime(2020, 1, 2, 3, 4, 5, 600_000, tzinfo=UTC).timestamp() * 1e9)
    assert media.file_date(moment, UTC) == "2020-01-02T03:04:05+00:00"
    east = timezone(timedelta(hours=10))
    assert media.file_date(moment, east) == "2020-01-02T13:04:05+10:00"


@pytest.mark.skipif(sys.platform == "win32", reason="time.tzset is not on Windows")
def test_file_date_uses_the_computers_time_zone() -> None:
    # 23:30 UTC on 1 January is already 2 January in Sydney (summer time, +11:00).
    moment = int(datetime(2020, 1, 1, 23, 30, tzinfo=UTC).timestamp() * 1e9)
    before = os.environ.get("TZ")
    os.environ["TZ"] = "Australia/Sydney"
    time.tzset()
    try:
        assert media.file_date(moment) == "2020-01-02T10:30:00+11:00"
    finally:
        if before is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = before
        time.tzset()
