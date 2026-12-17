# SPDX-License-Identifier: Apache-2.0
"""Thumbnails and media metadata of photos and videos (SPEC 4.2, 5.1 step 5, 6 and 8).

``prepare`` reads one local file and returns its media metadata and its thumbnails as WebP
bytes in memory. It only reads the file: no temporary file, no network call (safety rules 2
and 5). Videos go through the ffmpeg program bundled with imageio-ffmpeg, run as a separate
process that may open local files and pipes only. Any problem with a file becomes a short
reason in the result; it never raises, so a thumbnail never stops an archive.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import unicodedata
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image, ImageOps

PHOTO = "photo"
VIDEO = "video"
OTHER = "other"

PHOTO_EXTENSIONS = frozenset(
    {".jpg", ".jpeg", ".jpe", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
)
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".m4v"})

# Variants and their longer side in pixels (SPEC 7).
GRID = "s256"
POSTER = "poster"
GRID_SIZE = 256
POSTER_SIZE = 640
GRID_QUALITY = 80
POSTER_QUALITY = 75
VARIANTS = (GRID, POSTER)

FROM_EXIF = "exif"
FROM_VIDEO = "video"
FROM_FILE = "file"

FFMPEG_TIMEOUT_S = 120
POSTER_AT_S = 1.0
TEXT_LIMIT = 100
EARLIEST_YEAR = 1900
SIXTEEN_BIT_TOP = 65535.0
TOO_LARGE = "the picture is too large to make a thumbnail safely"

_heif_registered = False


@dataclass(frozen=True)
class Media:
    """What IceDepot records about a photo or video (the catalog's ``media`` table)."""

    kind: str
    captured_at: str | None = None
    captured_from: str | None = None
    width: int | None = None
    height: int | None = None
    duration_s: float | None = None
    camera: str | None = None
    lens: str | None = None
    lat: float | None = None
    lon: float | None = None

    @property
    def own_capture_date(self) -> str | None:
        """The capture date when the file itself gives it (not the file date)."""
        return self.captured_at if self.captured_from in (FROM_EXIF, FROM_VIDEO) else None

    def as_dict(self) -> dict[str, object]:
        """The values that are set, for the manifest."""
        values: dict[str, object] = {
            "kind": self.kind,
            "captured_at": self.captured_at,
            "captured_from": self.captured_from,
            "width": self.width,
            "height": self.height,
            "duration_s": self.duration_s,
            "camera": self.camera,
            "lens": self.lens,
            "lat": self.lat,
            "lon": self.lon,
        }
        return {key: value for key, value in values.items() if value is not None}


@dataclass(frozen=True)
class Prepared:
    """A file's media metadata and thumbnails, ready to upload once the original is verified.

    ``media`` is None for files that are not photos or videos, and when the file changed
    while it was read. ``problem`` says why a thumbnail could not be made.
    """

    media: Media | None
    thumbnails: dict[str, bytes] = field(default_factory=dict)
    problem: str = ""


def kind_of(name: str) -> str:
    """``photo``, ``video`` or ``other``, by the file name's extension."""
    suffix = Path(name).suffix.lower()
    if suffix in PHOTO_EXTENSIONS:
        return PHOTO
    if suffix in VIDEO_EXTENSIONS:
        return VIDEO
    return OTHER


def file_date(mtime_ns: int, zone: tzinfo | None = None) -> str:
    """A modified time as ISO 8601 text in this computer's time zone (or ``zone``).

    Such as ``2020-01-02T10:04:05+07:00``: the day matches the one the user sees for the file.
    """
    seconds = mtime_ns // 1_000_000_000
    moment = datetime.fromtimestamp(seconds, zone) if zone else datetime.fromtimestamp(seconds)
    return moment.astimezone(zone).isoformat()


def prepare(
    path: Path,
    *,
    size: int,
    mtime_ns: int,
    ffmpeg: Callable[[], str] | None = None,
) -> Prepared:
    """Read the media metadata of one file and make its thumbnails.

    ``size`` and ``mtime_ns`` are the values read when the file was hashed; a file that no
    longer has them gets nothing (its upload then reports it as changed). ``ffmpeg`` returns
    the path of the ffmpeg program; by default, the one bundled with imageio-ffmpeg.
    """
    kind = kind_of(path.name)
    if kind == OTHER:
        return Prepared(media=None)
    if not _unchanged(path, size, mtime_ns):
        return Prepared(media=None, problem="the file changed since it was hashed")
    if kind == PHOTO:
        media, thumbnails, problem = _photo(path)
    else:
        media, thumbnails, problem = _video(path, ffmpeg or _bundled_ffmpeg)
    if not _unchanged(path, size, mtime_ns):
        return Prepared(media=None, problem="the file changed while its thumbnail was made")
    media = _with_file_date(media or Media(kind=kind), mtime_ns)
    return Prepared(media=media, thumbnails=thumbnails, problem=problem)


def _unchanged(path: Path, size: int, mtime_ns: int) -> bool:
    try:
        info = os.stat(path, follow_symlinks=False)
    except OSError:
        return False
    return (info.st_size, info.st_mtime_ns) == (size, mtime_ns)


def _with_file_date(media: Media, mtime_ns: int) -> Media:
    if media.captured_at is not None:
        return media
    return Media(
        **{**media.__dict__, "captured_at": file_date(mtime_ns), "captured_from": FROM_FILE}
    )


# Pictures


def _register_heif() -> None:
    global _heif_registered
    if not _heif_registered:
        from pillow_heif import register_heif_opener

        register_heif_opener()
        _heif_registered = True


def _webp(image: Image.Image, longest: int, quality: int) -> bytes:
    """A copy of the picture, at most ``longest`` pixels on its longer side, as WebP bytes.

    No ``exif`` argument is given, so the WebP holds no EXIF or GPS data.
    """
    copy = _displayable(image)
    copy.thumbnail((longest, longest), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    copy.save(out, format="WEBP", quality=quality, method=4)
    return out.getvalue()


def _displayable(image: Image.Image) -> Image.Image:
    """A copy in RGB or RGBA, keeping transparency and the tones of 16-bit pictures."""
    if image.mode in ("RGB", "RGBA"):
        return image.copy()
    if image.mode in ("I", "F") or image.mode.startswith("I;16"):
        # 16-bit (or wider) grey: scale to 8 bits; a plain convert would clip to white.
        grey = image.convert("I") if image.mode.startswith("I;16") else image
        extrema = grey.getextrema()
        top = extrema[1] if isinstance(extrema[1], (int, float)) else SIXTEEN_BIT_TOP
        high = float(top)
        scale = 255.0 / (high if high > SIXTEEN_BIT_TOP else SIXTEEN_BIT_TOP)
        scaled = grey.point(lambda value: value * scale)
        return scaled.convert("L").convert("RGB")
    transparent = "A" in image.getbands() or "transparency" in image.info
    return image.convert("RGBA" if transparent else "RGB")


def _too_large(image: Image.Image) -> bool:
    """Over Pillow's safe size (it only warns up to twice that), except JPEGs.

    JPEGs are decoded at a reduced size (``draft``), so a large camera JPEG stays cheap.
    """
    width, height = image.size
    limit = Image.MAX_IMAGE_PIXELS
    return image.format != "JPEG" and limit is not None and width * height > limit


def _photo(path: Path) -> tuple[Media, dict[str, bytes], str]:
    _register_heif()
    media = Media(kind=PHOTO)
    try:
        with warnings.catch_warnings():
            # Checked below instead: Pillow only warns for pictures up to twice its limit.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(path)
        with image:
            exif = image.getexif()
            media = _exif_media(exif)
            full_size = image.size
            if _too_large(image):
                width, height = _shown_size(full_size, exif.get(ExifTags.Base.Orientation))
                media = Media(**{**media.__dict__, "width": width, "height": height})
                return media, {}, TOO_LARGE
            if image.format == "JPEG":
                # Decode at a reduced size: much faster for large JPEGs.
                image.draft("RGB", (GRID_SIZE * 2, GRID_SIZE * 2))
            upright = ImageOps.exif_transpose(image)
            width, height = _shown_size(full_size, exif.get(ExifTags.Base.Orientation))
            media = Media(**{**media.__dict__, "width": width, "height": height})
            return media, {GRID: _webp(upright, GRID_SIZE, GRID_QUALITY)}, ""
    except Image.DecompressionBombError:
        return media, {}, TOO_LARGE
    except Exception as error:  # any decoder error: never stop the archive
        return media, {}, f"the picture cannot be read ({_short(error)})"


def _shown_size(size: tuple[int, int], orientation: object) -> tuple[int, int]:
    """Width and height as the photo is shown, from its full size (not a reduced draft).

    pillow-heif turns HEIC photos upright itself and then reports orientation 1.
    """
    width, height = size
    if orientation in (5, 6, 7, 8):
        return height, width
    return width, height


def _short(error: BaseException) -> str:
    text = str(error).splitlines()[0] if str(error) else type(error).__name__
    return _clean(text, 160) or type(error).__name__


def _clean(value: object, limit: int = TEXT_LIMIT) -> str | None:
    """Printable text, cut to ``limit`` characters; None when nothing is left."""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if not isinstance(value, str):
        return None
    text = "".join(ch for ch in value if unicodedata.category(ch)[0] != "C")
    text = " ".join(text.split())[:limit].strip()
    return text or None


def _exif_media(exif: Image.Exif) -> Media:
    details = exif.get_ifd(ExifTags.IFD.Exif)
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    captured = _exif_date(
        details.get(ExifTags.Base.DateTimeOriginal), details.get(ExifTags.Base.OffsetTimeOriginal)
    ) or _exif_date(exif.get(ExifTags.Base.DateTime), details.get(ExifTags.Base.OffsetTime))
    make = _clean(exif.get(ExifTags.Base.Make))
    model = _clean(exif.get(ExifTags.Base.Model))
    if make and model and model.lower().startswith(make.lower()):
        camera: str | None = model
    else:
        camera = _clean(" ".join(part for part in (make, model) if part))
    lat, lon = _gps(gps)
    return Media(
        kind=PHOTO,
        captured_at=captured,
        captured_from=FROM_EXIF if captured else None,
        camera=camera,
        lens=_clean(details.get(ExifTags.Base.LensModel)),
        lat=lat,
        lon=lon,
    )


_EXIF_DATE = re.compile(r"^\s*(\d{4}):(\d{2}):(\d{2})[ T](\d{2}):(\d{2}):(\d{2})")
_OFFSET = re.compile(r"^\s*([+-])(\d{2}):?(\d{2})\s*$")


def _exif_date(value: object, offset: object = None) -> str | None:
    text = _clean(value)
    if text is None:
        return None
    found = _EXIF_DATE.match(text)
    if found is None:
        return None
    try:
        year, month, day, hour, minute, second = (int(part) for part in found.groups())
        moment = datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None
    if not _plausible(moment.year):
        return None
    shown = moment.strftime("%Y-%m-%dT%H:%M:%S")
    zone = _OFFSET.match(_clean(offset) or "")
    if zone is not None:
        sign, hours, minutes = zone.groups()
        if int(hours) <= 14 and int(minutes) < 60:
            shown += f"{sign}{hours}:{minutes}"
    return shown


def _plausible(year: int) -> bool:
    return EARLIEST_YEAR <= year <= datetime.now(UTC).year + 1


def _gps(gps: dict[int, Any]) -> tuple[float | None, float | None]:
    lat = _degrees(gps.get(ExifTags.GPS.GPSLatitude), gps.get(ExifTags.GPS.GPSLatitudeRef), 90)
    lon = _degrees(gps.get(ExifTags.GPS.GPSLongitude), gps.get(ExifTags.GPS.GPSLongitudeRef), 180)
    if lat is None or lon is None:
        return None, None
    return lat, lon


def _degrees(value: object, ref: object, limit: int) -> float | None:
    """Degrees, minutes and seconds with N/S/E/W as signed decimal degrees."""
    if not isinstance(value, tuple | list) or len(value) != 3:
        return None
    try:
        degrees, minutes, seconds = (float(part) for part in value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    total = degrees + minutes / 60 + seconds / 3600
    if total != total or total > limit:  # NaN from a 0/0 rational, or out of range
        return None
    reference = _clean(ref) or ""
    if reference.upper().startswith(("S", "W")):
        total = -total
    return round(total, 6)


# Videos


class _NoFfmpeg(Exception):
    pass


def _bundled_ffmpeg() -> str:
    try:
        import imageio_ffmpeg

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as error:
        raise _NoFfmpeg(_short(error)) from None


def _ffmpeg_frame(program: str, path: Path, at: float) -> tuple[bytes, str]:
    """One PNG frame ``at`` seconds in, and ffmpeg's description of the file."""
    command = [
        program,
        "-hide_banner",
        "-nostdin",
        # Local files and pipes only: never a network address (safety rule 5).
        "-protocol_whitelist",
        "file,pipe",
        "-ss",
        f"{at:.3f}",
        "-i",
        # "file:" so a name with a colon is never read as another protocol.
        f"file:{path.resolve()}",
        "-frames:v",
        "1",
        "-f",
        "image2pipe",
        "-vcodec",
        "png",
        "pipe:1",
    ]
    done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        command,
        capture_output=True,
        timeout=FFMPEG_TIMEOUT_S,
        check=False,
        stdin=subprocess.DEVNULL,
    )
    return done.stdout, done.stderr.decode("utf-8", errors="replace")


def _video(path: Path, ffmpeg: Callable[[], str]) -> tuple[Media, dict[str, bytes], str]:
    media = Media(kind=VIDEO)
    try:
        program = ffmpeg()
    except Exception as error:
        return media, {}, f"ffmpeg is not available ({_short(error)})"
    try:
        frame, described = _ffmpeg_frame(program, path, POSTER_AT_S)
        media = parse_ffmpeg(described)
        if not frame and media.duration_s is not None and media.duration_s < 2 * POSTER_AT_S:
            frame, _ = _ffmpeg_frame(program, path, 0.0)
    except subprocess.TimeoutExpired:
        return media, {}, f"ffmpeg took longer than {FFMPEG_TIMEOUT_S} seconds"
    except OSError as error:
        return media, {}, f"ffmpeg could not be started ({_short(error)})"
    if not frame:
        return media, {}, "ffmpeg found no picture in the video"
    try:
        with Image.open(io.BytesIO(frame)) as image:
            image.load()
            return (
                media,
                {
                    GRID: _webp(image, GRID_SIZE, GRID_QUALITY),
                    POSTER: _webp(image, POSTER_SIZE, POSTER_QUALITY),
                },
                "",
            )
    except Exception as error:
        return media, {}, f"the video frame cannot be read ({_short(error)})"


_DURATION = re.compile(r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)")
_VIDEO_STREAM = re.compile(r"Stream #\d+:\d+.*?: Video: (.*)")
_DIMENSIONS = re.compile(r"\b(\d{2,5})x(\d{2,5})\b")
_ROTATION = re.compile(r"rotation of (-?\d+(?:\.\d+)?) degrees|^\s*rotate\s*:\s*(-?\d+)", re.M)
_TAG = re.compile(r"^\s*([A-Za-z0-9_.\-]+)\s*:\s?(.*)$")
_ISO6709 = re.compile(r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)")


def parse_ffmpeg(text: str) -> Media:
    """Media metadata from what ``ffmpeg -i`` writes about its first input."""
    section = text.split("Output #", 1)[0]
    tags: dict[str, str] = {}
    for line in section.splitlines():
        found = _TAG.match(line)
        if found is not None:
            tags.setdefault(found.group(1).lower(), found.group(2).strip())
    duration = None
    found_duration = _DURATION.search(section)
    if found_duration is not None:
        hours, minutes, seconds = found_duration.groups()
        duration = round(int(hours) * 3600 + int(minutes) * 60 + float(seconds), 3)
    width = height = None
    stream = _VIDEO_STREAM.search(section)
    if stream is not None:
        size = _DIMENSIONS.search(stream.group(1))
        if size is not None:
            width, height = int(size.group(1)), int(size.group(2))
    rotation = _ROTATION.search(section)
    if rotation is not None and width is not None and height is not None:
        angle = round(float(rotation.group(1) or rotation.group(2))) % 180
        if angle == 90:
            width, height = height, width
    captured = _video_date(tags.get("com.apple.quicktime.creationdate")) or _video_date(
        tags.get("creation_time")
    )
    make = _clean(tags.get("com.apple.quicktime.make"))
    model = _clean(tags.get("com.apple.quicktime.model"))
    camera = model if make and model and model.lower().startswith(make.lower()) else None
    camera = camera or _clean(" ".join(part for part in (make, model) if part))
    lat, lon = _iso6709(
        tags.get("com.apple.quicktime.location.iso6709") or tags.get("location") or ""
    )
    return Media(
        kind=VIDEO,
        captured_at=captured,
        captured_from=FROM_VIDEO if captured else None,
        width=width,
        height=height,
        duration_s=duration,
        camera=camera,
        lat=lat,
        lon=lon,
    )


def _video_date(value: str | None) -> str | None:
    """ISO text with offset (QuickTime) or UTC (``creation_time``), checked and tidied."""
    text = _clean(value)
    if text is None:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if not _plausible(moment.year):
        return None
    moment -= timedelta(microseconds=moment.microsecond)
    if moment.tzinfo is None:
        return moment.strftime("%Y-%m-%dT%H:%M:%S")
    offset = moment.utcoffset() or timedelta(0)
    if offset == timedelta(0):
        return moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    return moment.isoformat()


def _iso6709(text: str) -> tuple[float | None, float | None]:
    found = _ISO6709.match(text.strip())
    if found is None:
        return None, None
    lat, lon = float(found.group(1)), float(found.group(2))
    if abs(lat) > 90 or abs(lon) > 180:
        return None, None
    return round(lat, 6), round(lon, 6)
