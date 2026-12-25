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
from PIL import EpsImagePlugin, Image
from PIL.JpegImagePlugin import JpegImageFile

from icedepot.core import bmff, media
from tests import box_fixtures as boxes
from tests.media_fixtures import photo, video

LINUX = media.Tools(system="linux", ffmpeg=imageio_ffmpeg.get_ffmpeg_exe())
NO_FFMPEG = media.Tools(system="linux")
REAL_DEFAULT_TOOLS = media.default_tools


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
    path = tmp_path / "notes.docx"
    path.write_bytes(b"PK")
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


def test_heic_photo_off_macos_keeps_its_date_and_size(tmp_path: Path) -> None:
    path = photo(tmp_path / "IMG_2.HEIC", (300, 400), taken="2019:07:14 16:12:33", offset="+07:00")
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem == media.HEIC_ON_MAC_ONLY
    assert prepared.media is not None
    assert prepared.media.captured_at == "2019-07-14T16:12:33+07:00"
    assert (prepared.media.width, prepared.media.height) == (300, 400)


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


def test_a_photo_of_two_pictures_is_read_like_a_jpeg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Many phones save a JPEG that holds a second, small picture (MPO)."""
    path = tmp_path / "phone.jpg"
    first = Image.new("RGB", (640, 480), "red")
    first.save(path, "MPO", save_all=True, append_images=[Image.new("RGB", (64, 48))])
    with Image.open(path) as image:
        assert image.format == "MPO"
    sizes: list[Any] = []
    draft = JpegImageFile.draft
    monkeypatch.setattr(
        JpegImageFile,
        "draft",
        lambda self, mode, size: sizes.append(size) or draft(self, mode, size),
    )
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 200_000)
    prepared = prepare(path)
    monkeypatch.undo()
    assert prepared.problem == "" and media.GRID in prepared.thumbnails
    assert sizes


@pytest.mark.parametrize("name", ["a.jpg", "a.png", "a.tif", "a.webp"])
def test_a_file_that_is_not_the_picture_its_name_says_starts_no_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    path = tmp_path / name
    path.write_bytes(
        b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 9 9\n%%EndComments\nshowpage\n%%EOF\n"
    )
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: pytest.fail("started a program"))
    monkeypatch.setattr(subprocess, "check_call", lambda *_, **__: pytest.fail("started one"))
    monkeypatch.setattr(EpsImagePlugin, "gs_binary", "gs")
    prepared = prepare(path, tools=NO_FFMPEG)
    assert prepared.thumbnails == {} and prepared.problem


@pytest.mark.parametrize("kind", ["GIF", "BMP", "AVIF", "PNG"])
def test_a_picture_saved_under_a_wrong_ending_keeps_its_thumbnail(
    tmp_path: Path, kind: str
) -> None:
    path = tmp_path / "a.jpg"
    Image.new("RGB", (60, 40), "blue").save(path, kind)
    assert media.GRID in prepare(path).thumbnails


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


def test_whether_a_photo_says_where_it_was_taken(tmp_path: Path) -> None:
    here = ((7.0, 53.0, 24.0), "N", (98.0, 23.0, 52.8), "E")
    for ending in ("jpg", "HEIC"):  # the two that an iPhone sends
        assert media.has_place(photo(tmp_path / f"a.{ending}", gps=here)) is True
        assert media.has_place(photo(tmp_path / f"b.{ending}")) is False
        broken = tmp_path / f"c.{ending}"
        broken.write_bytes(b"no picture")
        assert media.has_place(broken) is None
    assert media.has_place(tmp_path / "video.mov") is None


def test_heic_with_phone_orientation_has_its_shown_size(tmp_path: Path) -> None:
    # Like a phone's HEIC: stored landscape, turned by its orientation (6: 90 degrees).
    path = photo(tmp_path / "IMG_4.HEIC", (400, 300), orientation=6, camera=("Apple", "iPhone 12"))
    prepared = prepare(path)
    assert prepared.media is not None
    assert (prepared.media.width, prepared.media.height) == (300, 400)
    assert prepared.media.camera == "Apple iPhone 12"


def test_heic_turned_by_its_rotation_box(tmp_path: Path) -> None:
    exif = boxes.exif_block(taken="2019:07:14 16:12:33", camera=("Apple", "iPhone 12"))
    path = boxes.still(tmp_path / "IMG_5.HEIC", (4032, 3024), turns=1, exif=exif, in_idat=True)
    prepared = prepare(path)
    assert prepared.media is not None
    assert (prepared.media.width, prepared.media.height) == (3024, 4032)
    assert prepared.media.captured_at == "2019-07-14T16:12:33"
    assert prepared.media.captured_from == media.FROM_EXIF


def test_heic_with_damaged_exif_keeps_its_size(tmp_path: Path) -> None:
    path = boxes.still(tmp_path / "IMG_6.HEIC", (640, 480), exif=b"\x00\x00\x00\x06garbage!")
    prepared = prepare(path)
    assert prepared.media is not None
    assert (prepared.media.width, prepared.media.height) == (640, 480)
    assert prepared.media.captured_from == media.FROM_FILE


def test_damaged_heic_gets_a_reason(tmp_path: Path) -> None:
    path = tmp_path / "IMG_7.HEIC"
    path.write_bytes(b"not a photo")
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem.startswith("the photo cannot be read")
    assert prepared.media is not None
    assert prepared.media.captured_from == media.FROM_FILE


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

    def and_touch(target: Path, *args: Any) -> Any:
        found = real(target, *args)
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


def test_no_ffmpeg_still_reads_the_video_date(tmp_path: Path) -> None:
    path = video(tmp_path / "clip.mp4", (640, 360), 2, created="2019-07-14T09:12:33Z")
    prepared = prepare(path, tools=NO_FFMPEG)
    assert prepared.thumbnails == {}
    assert prepared.problem == media.NO_FFMPEG
    assert prepared.problem in media.LIMITATIONS
    found = prepared.media
    assert found is not None
    assert found.captured_at == "2019-07-14T09:12:33Z"
    assert found.captured_from == media.FROM_VIDEO
    assert (found.width, found.height) == (640, 360)
    assert found.duration_s == pytest.approx(2.0)


def test_ffmpeg_cannot_be_started(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, tools=media.Tools(system="linux", ffmpeg=str(tmp_path / "nothing")))
    assert prepared.problem.startswith("ffmpeg could not be started")
    assert prepared.media is not None
    assert prepared.media.captured_from == media.FROM_FILE


def fake(
    output: bytes = b"", seen: list[list[str]] | None = None, *, system: str = "linux"
) -> media.Tools:
    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        if seen is not None:
            seen.append(command)
        return subprocess.CompletedProcess(command, 0, output, b"")

    return media.Tools(system=system, ffmpeg="ffmpeg", run=run)


def test_ffmpeg_too_slow(tmp_path: Path) -> None:
    def slow(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        raise subprocess.TimeoutExpired(command, timeout)

    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, tools=media.Tools(system="linux", ffmpeg="ffmpeg", run=slow))
    assert prepared.problem == "ffmpeg took longer than 120 seconds"


def test_ffmpeg_command_allows_local_files_only(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    path = tmp_path / "http:clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, tools=fake(seen=seen), previews=media.NO_PREVIEWS)
    assert prepared.problem == "ffmpeg found no picture in the video"
    assert len(seen) == 2  # a short or unknown video is tried again at its first frame
    command = seen[0]
    assert command[command.index("-protocol_whitelist") + 1] == "file,pipe"
    assert command[command.index("-i") + 1] == f"file:{path.resolve()}"
    assert command[-1] == "pipe:1"
    assert seen[1][seen[1].index("-ss") + 1] == "0.000"


@pytest.mark.parametrize(
    "playlist",
    [
        "#EXTM3U\n#EXTINF:1,\nother.ts\n#EXT-X-ENDLIST\n",
        "ffconcat version 1.0\nfile other.ts\n",
    ],
)
def test_a_playlist_named_as_a_video_reads_no_other_file(tmp_path: Path, playlist: str) -> None:
    other = video(tmp_path / "other.mp4")
    subprocess.run(  # noqa: S603 - the test's own ffmpeg
        [str(LINUX.ffmpeg), "-v", "error", "-i", other, "-c", "copy", tmp_path / "other.ts"],
        check=True,
    )
    path = tmp_path / "clip.mp4"
    path.write_text(playlist)
    assert prepare(path).problem == "ffmpeg found no picture in the video"
    clip, problem = media.make_clip(path, LINUX)
    assert clip is None and problem
    # A video saved under another ending is still read.
    (tmp_path / "other.ts").replace(path)
    assert media.GRID in prepare(path, tools=LINUX).thumbnails


def test_long_video_is_not_tried_twice(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    path = boxes.movie(tmp_path / "long.mov", seconds=60)
    prepared = prepare(path, tools=fake(seen=seen), previews=media.NO_PREVIEWS)
    assert prepared.problem == "ffmpeg found no picture in the video"
    assert len(seen) == 1


def test_unreadable_video_frame(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, tools=fake(b"not a png"))
    assert prepared.problem.startswith("the video frame cannot be read")


def test_damaged_video(tmp_path: Path) -> None:
    path = tmp_path / "clip.mov"
    path.write_bytes(b"not a video at all")
    prepared = prepare(path)
    assert prepared.thumbnails == {}
    assert prepared.problem == "ffmpeg found no picture in the video"
    assert prepared.media is not None
    assert prepared.media.kind == media.VIDEO


# --- macOS Quick Look (faked: tests run on any computer) -----------------------


def quick_look(
    size: tuple[int, int] | None = (300, 400),
    seen: list[list[str]] | None = None,
    error: BaseException | None = None,
) -> media.Tools:
    """A fake ``qlmanage``: writes a PNG of ``size`` into the folder given after ``-o``."""

    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        if seen is not None:
            seen.append(list(command))
        if error is not None:
            raise error
        if size is not None:
            folder = Path(command[command.index("-o") + 1])
            image = Image.new("RGB", size, (220, 30, 30))
            image.save(folder / (Path(command[-1]).name + ".png"))
        return subprocess.CompletedProcess(command, 0, b"", b"")

    return media.Tools(system="darwin", run=run)


def test_heic_thumbnail_on_macos(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    path = photo(tmp_path / "IMG_2.HEIC", (300, 400), taken="2019:07:14 16:12:33")
    before = files_in(tmp_path)
    prepared = prepare(path, tools=quick_look(seen=seen), previews=media.NO_PREVIEWS)
    assert prepared.problem == ""
    assert set(prepared.thumbnails) == {media.GRID}
    assert picture(prepared.thumbnails[media.GRID]).size == (192, 256)
    assert prepared.media is not None
    assert prepared.media.captured_at == "2019-07-14T16:12:33"
    command = seen[0]
    assert command[:3] == [media.QUICK_LOOK, "-t", "-s"]
    assert command[-1] == str(path.resolve())
    output = Path(command[command.index("-o") + 1])
    assert output.parent != tmp_path  # a private temporary folder, removed afterwards
    assert not output.exists()
    assert files_in(tmp_path) == before


def test_video_thumbnails_on_macos(tmp_path: Path) -> None:
    path = boxes.movie(
        tmp_path / "IMG_0001.MOV", created=datetime(2019, 7, 14, 9, 12, 33, tzinfo=UTC)
    )
    prepared = prepare(path, tools=quick_look((640, 360)), previews=media.NO_PREVIEWS)
    assert prepared.problem == ""
    assert picture(prepared.thumbnails[media.POSTER]).size == (640, 360)
    assert picture(prepared.thumbnails[media.GRID]).size == (256, 144)
    assert prepared.media is not None
    assert prepared.media.captured_at == "2019-07-14T09:12:33Z"


@pytest.mark.parametrize(
    ("tools", "problem"),
    [
        (quick_look(None), "macOS made no thumbnail for this file"),
        (
            quick_look(error=subprocess.TimeoutExpired("qlmanage", 120)),
            "Quick Look took longer than 120 seconds",
        ),
        (quick_look(error=FileNotFoundError("qlmanage")), "Quick Look could not be started"),
    ],
)
def test_quick_look_failures(tmp_path: Path, tools: media.Tools, problem: str) -> None:
    for path in (photo(tmp_path / "a.heic"), boxes.movie(tmp_path / "b.mov")):
        prepared = prepare(path, tools=tools, previews=media.NO_PREVIEWS)
        assert prepared.thumbnails == {}
        assert prepared.problem.startswith(problem)
        assert prepared.media is not None


def test_unreadable_quick_look_picture(tmp_path: Path) -> None:
    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        (Path(command[command.index("-o") + 1]) / "x.png").write_bytes(b"not a png")
        return subprocess.CompletedProcess(command, 0, b"", b"")

    tools = media.Tools(system="darwin", run=run)
    prepared = prepare(boxes.movie(tmp_path / "b.mov"), tools=tools, previews=media.NO_PREVIEWS)
    assert prepared.problem.startswith("the thumbnail from macOS cannot be read")


def test_macos_never_uses_ffmpeg(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    tools = media.Tools(system="darwin", ffmpeg="ffmpeg", run=quick_look(seen=seen).run)
    prepare(boxes.movie(tmp_path / "b.mov"), tools=tools, previews=media.NO_PREVIEWS)
    assert [command[0] for command in seen] == [media.QUICK_LOOK]


# --- Finding the tools of this computer ---------------------------------------


def test_default_tools_on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(media.sys, "platform", "darwin")
    assert REAL_DEFAULT_TOOLS() == media.Tools(system="darwin")


def test_ffmpeg_on_the_path_comes_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program = tmp_path / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
    program.write_bytes(b"")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    # On Windows, keep the real platform: shutil.which reads sys.platform (Python 3.12+) and
    # would stop looking for "ffmpeg.exe" under a fake "linux".
    if sys.platform != "win32":
        monkeypatch.setattr(media.sys, "platform", "linux")
    tools = REAL_DEFAULT_TOOLS()
    assert tools.system in ("linux", "win32")
    assert tools.ffmpeg is not None
    assert Path(tools.ffmpeg).parent == tmp_path


def test_ffmpeg_from_the_video_extra(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert media.find_ffmpeg() == imageio_ffmpeg.get_ffmpeg_exe()


def test_no_ffmpeg_at_all(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def missing() -> str:
        raise RuntimeError("No ffmpeg exe could be found")

    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(imageio_ffmpeg, "get_ffmpeg_exe", missing)
    assert media.find_ffmpeg() is None
    monkeypatch.setitem(sys.modules, "imageio_ffmpeg", None)  # the extra is not installed
    assert media.find_ffmpeg() is None


# --- Video metadata read from the file itself ---------------------------------


def test_phone_video_metadata(tmp_path: Path) -> None:
    tags = {
        "com.apple.quicktime.creationdate": "2019-07-14T16:12:33+0700",
        "com.apple.quicktime.make": "Apple",
        "com.apple.quicktime.model": "iPhone 12",
        "com.apple.quicktime.location.ISO6709": "+07.8900+098.3980+005.000/",
    }
    path = boxes.movie(
        tmp_path / "IMG_0001.MOV",
        created=datetime(2019, 7, 14, 9, 12, 34, tzinfo=UTC),
        seconds=62.5,
        matrix=boxes.QUARTER_TURN,
        extra=boxes.quicktime_meta(tags),
    )
    found = media.movie_media(bmff.read_movie(path))
    assert found.captured_at == "2019-07-14T16:12:33+07:00"
    assert found.captured_from == media.FROM_VIDEO
    assert found.duration_s == pytest.approx(62.5)
    assert (found.width, found.height) == (1080, 1920)
    assert found.camera == "Apple iPhone 12"
    assert (found.lat, found.lon) == (7.89, 98.398)


def test_plain_video_metadata(tmp_path: Path) -> None:
    path = boxes.movie(
        tmp_path / "x.mp4",
        created=datetime(2019, 7, 14, 9, 12, 33, tzinfo=UTC),
        size=(1280, 720),
        matrix=boxes.HALF_TURN,
        extra=boxes.box(b"udta", boxes.xyz("-33.8667+151.2000/")),
    )
    found = media.movie_media(bmff.read_movie(path))
    assert found.captured_at == "2019-07-14T09:12:33Z"
    assert (found.width, found.height) == (1280, 720)
    assert (found.lat, found.lon) == (-33.8667, 151.2)
    assert found.camera is None


def test_camera_model_that_names_the_maker(tmp_path: Path) -> None:
    tags = {"com.apple.quicktime.make": "Canon", "com.apple.quicktime.model": "Canon EOS R6"}
    path = boxes.movie(tmp_path / "x.mov", extra=boxes.quicktime_meta(tags, full_box=True))
    assert media.movie_media(bmff.read_movie(path)).camera == "Canon EOS R6"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("not a date", None),
        ("1850-01-01T00:00:00Z", None),
        ("2019-07-14T09:12:33", "2019-07-14T09:12:33"),
        ("2019-07-14T09:12:33.250Z", "2019-07-14T09:12:33Z"),
    ],
)
def test_video_dates(tmp_path: Path, value: str, expected: str | None) -> None:
    path = boxes.movie(tmp_path / "x.mov", extra=boxes.quicktime_meta({bmff.CREATION_DATE: value}))
    assert media.movie_media(bmff.read_movie(path)).captured_at == expected


def test_video_positions_out_of_range_are_left_out(tmp_path: Path) -> None:
    path = boxes.movie(
        tmp_path / "x.mp4", extra=boxes.box(b"udta", boxes.xyz("+95.0000+200.0000/"))
    )
    found = media.movie_media(bmff.read_movie(path))
    assert (found.lat, found.lon) == (None, None)


def test_video_with_nothing_known() -> None:
    assert media.movie_media(bmff.Movie()) == media.Media(kind=media.VIDEO)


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


# --- Previews: 1600 px photos and 10-second clips (SPEC 4.2) -------------------


def test_photo_preview_is_512_px_without_metadata_by_default(tmp_path: Path) -> None:
    path = photo(tmp_path / "big.jpg", (4000, 3000), taken="2019:07:14 16:12:33", orientation=6)
    prepared = prepare(path, tools=LINUX)
    assert prepared.problem == ""
    assert prepared.preview_problem == ""
    assert set(prepared.thumbnails) == {media.GRID, media.P512}
    preview = picture(prepared.thumbnails[media.P512])
    assert preview.format == "WEBP"
    assert preview.size == (384, 512)  # turned upright like the grid thumbnail
    assert not preview.getexif()
    assert picture(prepared.thumbnails[media.GRID]).size == (192, 256)


def test_photo_preview_of_1024_px_when_chosen(tmp_path: Path) -> None:
    path = photo(tmp_path / "big.jpg", (4032, 3024))
    prepared = prepare(path, tools=LINUX, previews=media.Previews(photo_size=1024))
    assert set(prepared.thumbnails) == {media.GRID, media.P1024}
    assert picture(prepared.thumbnails[media.P1024]).size == (1024, 768)
    assert picture(prepared.thumbnails[media.GRID]).size == (256, 192)


@pytest.mark.parametrize(
    ("choice", "problem"),
    [({"photo_size": 1600}, "512 or 1024 pixels"), ({"clip_seconds": 30}, "5 or 10 seconds")],
)
def test_previews_refuse_sizes_not_offered(choice: dict[str, int], problem: str) -> None:
    with pytest.raises(ValueError, match=problem):
        media.Previews(**choice)


def test_previews_describe_what_they_make() -> None:
    assert media.Previews().describe() == "512 px photos, 5-second video clips"
    larger = media.Previews(photo_size=1024, clip_seconds=10)
    assert (larger.photo_variant, larger.clip_variant) == (media.P1024, media.CLIP_10S)
    assert larger.describe() == "1024 px photos, 10-second video clips"
    assert media.Previews(photos=False, clip_seconds=10).describe() == "10-second video clips"
    assert media.NO_PREVIEWS.describe() == ""


def test_small_photo_preview_is_not_enlarged(tmp_path: Path) -> None:
    prepared = prepare(photo(tmp_path / "small.png", (400, 300)), tools=LINUX)
    assert picture(prepared.thumbnails[media.P512]).size == (400, 300)


def test_photo_preview_can_be_turned_off(tmp_path: Path) -> None:
    path = photo(tmp_path / "a.jpg")
    off = media.Previews(photos=False, clips=True)
    prepared = prepare(path, tools=LINUX, previews=off)
    assert set(prepared.thumbnails) == {media.GRID}
    assert prepared.preview_problem == ""


def test_photo_without_thumbnail_has_no_preview_either(tmp_path: Path) -> None:
    path = tmp_path / "broken.jpg"
    path.write_bytes(b"not a picture")
    prepared = prepare(path, tools=LINUX)
    assert prepared.thumbnails == {}
    assert prepared.preview_problem == prepared.problem


@pytest.mark.parametrize(
    ("size", "variant", "shown"), [(512, media.P512, (384, 512)), (1024, media.P1024, (768, 1024))]
)
def test_heic_preview_on_macos_asks_quick_look_for_the_chosen_size(
    tmp_path: Path, size: int, variant: str, shown: tuple[int, int]
) -> None:
    seen: list[list[str]] = []
    path = photo(tmp_path / "IMG_2.HEIC", (300, 400))
    chosen = media.Previews(photo_size=size)
    prepared = prepare(path, tools=quick_look(shown, seen=seen), previews=chosen)
    assert prepared.problem == ""
    assert set(prepared.thumbnails) == {media.GRID, variant}
    assert picture(prepared.thumbnails[variant]).size == shown
    assert picture(prepared.thumbnails[media.GRID]).size == (192, 256)
    assert [command[command.index("-s") + 1] for command in seen] == [str(size)]


def clip_facts(data: bytes, folder: Path) -> bmff.Movie:
    target = folder / "seen.mp4"
    target.write_bytes(data)
    return bmff.read_movie(target)


@pytest.mark.parametrize(
    ("size", "expected"),
    [((1920, 1080), (854, 480)), ((1080, 1920), (480, 854)), ((320, 240), (320, 240))],
)
def test_video_clip_is_5_seconds_480p_by_default(
    tmp_path: Path, size: tuple[int, int], expected: tuple[int, int]
) -> None:
    path = video(tmp_path / "in" / "film.mp4", size, 12, created="2019-07-14T09:12:33Z")
    prepared = prepare(path, tools=LINUX)
    assert prepared.preview_problem == ""
    assert media.CLIP_10S not in prepared.thumbnails
    data = prepared.thumbnails[media.CLIP_5S]
    assert data[4:8] == b"ftyp"
    assert data.index(b"moov") < data.index(b"mdat")  # starts playing before it is all read
    facts = clip_facts(data, tmp_path)
    assert (facts.width, facts.height) == expected
    assert facts.duration_s == pytest.approx(5.0, abs=0.3)
    assert facts.created is None  # no date, place or device copied into the clip


def test_video_clip_of_10_seconds_when_chosen(tmp_path: Path) -> None:
    path = video(tmp_path / "in" / "film.mp4", (640, 360), 12)
    prepared = prepare(path, tools=LINUX, previews=media.Previews(clip_seconds=10))
    assert prepared.preview_problem == ""
    assert media.CLIP_5S not in prepared.thumbnails
    facts = clip_facts(prepared.thumbnails[media.CLIP_10S], tmp_path)
    assert facts.duration_s == pytest.approx(10.0, abs=0.3)


def test_video_clip_keeps_the_sound_as_aac(tmp_path: Path) -> None:
    path = video(tmp_path / "in" / "film.mp4", (640, 360), 2, sound=True)
    data = prepare(path, tools=LINUX).thumbnails[media.CLIP_5S]
    assert b"mp4a" in data
    assert clip_facts(data, tmp_path).duration_s == pytest.approx(2.0, abs=0.3)


def test_clip_leaves_the_folder_and_temp_untouched(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    video(folder / "film.mp4", (320, 240), 1)
    before = files_in(folder)
    seen: list[list[str]] = []

    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        seen.append(command)
        return subprocess.run(command, capture_output=True, timeout=timeout, check=False)  # noqa: S603

    tools = media.Tools(system="linux", ffmpeg=imageio_ffmpeg.get_ffmpeg_exe(), run=run)
    clip, problem = media.make_clip(folder / "film.mp4", tools)
    assert problem == ""
    assert clip is not None
    assert files_in(folder) == before
    output = Path(seen[-1][-1].removeprefix("file:"))
    assert output.parent.name.startswith("icedepot-clip-")
    assert not output.parent.exists()


def test_clips_can_be_turned_off(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepare(path, tools=fake(seen=seen), previews=media.Previews(photos=True, clips=False))
    assert all("-c:v" not in command for command in seen)


def test_no_ffmpeg_means_no_clip(tmp_path: Path) -> None:
    path = video(tmp_path / "clip.mp4", (320, 240), 1)
    prepared = prepare(path, tools=NO_FFMPEG)
    assert media.CLIP_5S not in prepared.thumbnails
    assert prepared.preview_problem == media.NO_FFMPEG_CLIP
    assert media.NO_FFMPEG_CLIP in media.LIMITATIONS


def encoders(
    works: set[str], seen: list[str], output: bytes = b"\0\0\0\x18ftypisom"
) -> media.Tools:
    """A fake ffmpeg whose H.264 encoders in ``works`` write ``output``; others fail."""

    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        if "-c:v" not in command:  # the poster frame
            return subprocess.CompletedProcess(command, 1, b"", b"")
        encoder = command[command.index("-c:v") + 1]
        seen.append(encoder)
        if encoder not in works:
            return subprocess.CompletedProcess(command, 1, b"", b"Unknown encoder")
        Path(command[-1].removeprefix("file:")).write_bytes(output)
        return subprocess.CompletedProcess(command, 0, b"", b"")

    return media.Tools(system="linux", ffmpeg="ffmpeg", run=run)


def test_clip_tries_the_next_h264_encoder(tmp_path: Path) -> None:
    seen: list[str] = []
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    clip, problem = media.make_clip(path, encoders({"libopenh264"}, seen))
    assert problem == ""
    assert clip is not None
    assert seen == ["libx264", "libopenh264"]


def test_clip_without_any_h264_encoder(tmp_path: Path) -> None:
    seen: list[str] = []
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    prepared = prepare(path, tools=encoders(set(), seen))
    assert seen == list(media.H264_ENCODERS)
    assert media.CLIP_5S not in prepared.thumbnails
    assert prepared.preview_problem == media.NO_H264


@pytest.mark.parametrize(
    ("output", "problem"),
    [
        (b"", "the preview clip is empty"),
        (b"<html>not a video</html>", "the preview clip is not an MP4 file"),
    ],
)
def test_clip_output_is_checked(tmp_path: Path, output: bytes, problem: str) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    tools = encoders({"libx264"}, [], output)
    clip, found = media.make_clip(path, tools)
    assert clip is None
    if output:
        assert found == problem
    else:
        assert found == media.NO_H264  # an empty file counts as a failed try


def test_too_large_clip_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(media, "CLIP_MAX_BYTES", 10)
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    clip, problem = media.make_clip(path, encoders({"libx264"}, []))
    assert clip is None
    assert problem.startswith("the preview clip is larger than")


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (subprocess.TimeoutExpired("ffmpeg", 600), "ffmpeg took longer than"),
        (FileNotFoundError("ffmpeg"), "ffmpeg could not be started"),
    ],
)
def test_clip_tool_failures(tmp_path: Path, error: BaseException, problem: str) -> None:
    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        raise error

    path = tmp_path / "clip.mp4"
    path.write_bytes(b"video")
    clip, found = media.make_clip(path, media.Tools(system="linux", ffmpeg="ffmpeg", run=run))
    assert clip is None
    assert found.startswith(problem)


def avconvert(
    seen: list[list[str]], *, works: bool = True, error: BaseException | None = None
) -> media.Tools:
    """A fake macOS: Quick Look writes a poster, avconvert writes a small MP4."""
    quick = quick_look((640, 360)).run

    def run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
        seen.append(list(command))
        if command[0] == media.QUICK_LOOK:
            return quick(command, timeout)
        if error is not None:
            raise error
        if not works:
            return subprocess.CompletedProcess(command, 1, b"", b"")
        target = Path(command[command.index("--output") + 1])
        target.write_bytes(b"\0\0\0\x18ftypmp42")
        return subprocess.CompletedProcess(command, 0, b"", b"")

    return media.Tools(system="darwin", ffmpeg="ffmpeg", run=run)


def test_clip_on_macos_uses_avconvert_never_ffmpeg(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    path = boxes.movie(tmp_path / "IMG_0001.MOV")
    prepared = prepare(path, tools=avconvert(seen))
    assert prepared.preview_problem == ""
    assert prepared.thumbnails[media.CLIP_5S][4:8] == b"ftyp"
    assert [command[0] for command in seen] == [media.QUICK_LOOK, media.AVCONVERT]
    command = seen[1]
    assert command[command.index("--preset") + 1] == media.AVCONVERT_PRESET
    assert command[command.index("--source") + 1] == str(path.resolve())
    assert command[command.index("--duration") + 1] == "5"
    assert Path(command[command.index("--output") + 1]).parent != tmp_path


def test_10_second_clip_on_macos(tmp_path: Path) -> None:
    seen: list[list[str]] = []
    path = boxes.movie(tmp_path / "IMG_0001.MOV")
    prepared = prepare(path, tools=avconvert(seen), previews=media.Previews(clip_seconds=10))
    assert set(prepared.thumbnails) >= {media.CLIP_10S}
    assert media.CLIP_5S not in prepared.thumbnails
    command = seen[1]
    assert command[command.index("--duration") + 1] == "10"


@pytest.mark.parametrize(
    ("tools", "problem"),
    [
        (avconvert([], works=False), "macOS could not make a preview clip of this video"),
        (
            avconvert([], error=subprocess.TimeoutExpired("avconvert", 120)),
            "avconvert took longer than",
        ),
        (avconvert([], error=FileNotFoundError("avconvert")), "avconvert could not be started"),
    ],
)
def test_avconvert_failures(tmp_path: Path, tools: media.Tools, problem: str) -> None:
    prepared = prepare(boxes.movie(tmp_path / "b.mov"), tools=tools)
    assert media.CLIP_5S not in prepared.thumbnails
    assert prepared.preview_problem.startswith(problem)
    assert prepared.problem == ""  # the poster is still made


@pytest.mark.parametrize(
    "when",
    [
        datetime(1970, 1, 1, tzinfo=UTC),
        datetime(1969, 12, 31, 23, 0, tzinfo=UTC),
        datetime(1904, 1, 1, tzinfo=UTC),  # the date old Macs and cameras give an unset clock
    ],
)
def test_file_date_before_or_at_1970(when: datetime) -> None:
    # Windows refuses such times in its own time functions; the file date never fails.
    moment = int(when.timestamp()) * 1_000_000_000
    found = datetime.fromisoformat(media.file_date(moment))
    assert found == when
    assert media.file_date(moment, UTC) == when.isoformat()


def test_file_date_when_the_local_zone_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(moment: datetime) -> datetime:
        raise OSError(22, "Invalid argument")

    monkeypatch.setattr(media, "_in_local_zone", refuse)
    east = timezone(timedelta(hours=7))
    monkeypatch.setattr(media, "_zone_today", lambda: east)
    assert media.file_date(0) == "1970-01-01T07:00:00+07:00"
    monkeypatch.setattr(media, "_zone_today", lambda: refuse(datetime.now()))
    assert media.file_date(0) == "1970-01-01T00:00:00+00:00"


def test_file_date_out_of_range() -> None:
    assert media.file_date(-(10**30)).startswith("0001-01-01")
    assert media.file_date(10**30).startswith("9999-12-31")
