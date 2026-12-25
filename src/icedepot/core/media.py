# SPDX-License-Identifier: Apache-2.0
"""Thumbnails, previews and media metadata of photos and videos (SPEC 4.2, 5.1 step 5, 6, 8).

``prepare`` reads one local file and returns its media metadata, its thumbnails and previews as
WebP bytes, and a video's preview clip as MP4 bytes, in memory. It only reads the file and
makes no network call (safety rules 2 and 5).

IceDepot needs no GPL-licensed code for this. Pillow makes the thumbnails of common pictures.
Video and HEIC metadata are read from the file's boxes (``bmff``). Frames that Pillow cannot
decode come from tools already on the computer: on macOS, Quick Look (``qlmanage``) for HEIC
photos and videos; on Windows and Linux, an ffmpeg the user installed (on the PATH, or from
the optional ``video`` extra), for videos only. Those tools run as separate processes; Quick
Look writes its picture into a private temporary folder of IceDepot's own, never next to the
user's files. Preview clips come from Apple's ``avconvert`` on macOS and from the user's
ffmpeg elsewhere, written into such a private temporary folder too. Any problem with a file
becomes a short reason in the result; it never raises, so a thumbnail never stops an archive.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any

from PIL import ExifTags, Image, ImageOps

from icedepot.core import bmff
from icedepot.core.processes import NO_WINDOW

PHOTO = "photo"
VIDEO = "video"
OTHER = "other"

PHOTO_EXTENSIONS = frozenset(
    {".jpg", ".jpeg", ".jpe", ".png", ".heic", ".heif", ".webp", ".tif", ".tiff"}
)
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".m4v"})
# What Pillow may read a photo as, whatever its name says: without a list it tries every decoder it
# has, and starts Ghostscript for a file that is really EPS. "JPEG" also reads phone JPEGs that hold
# two pictures, which Pillow then calls MPO.
_FORMATS = ("JPEG", "PNG", "TIFF", "WEBP", "GIF", "BMP", "AVIF")
_JPEGS = ("JPEG", "MPO")
# What ffmpeg may read a video as: a real video file, whatever its name says, never a playlist,
# which names other files to read.
_VIDEO_FORMATS = "mov,matroska,avi,mpegts,mpeg,asf,flv"
HEIF_EXTENSIONS = frozenset({".heic", ".heif"})
# Files of kind ``other`` that get a thumbnail of their first page (and a preview with the
# photo previews). The rest get an icon by type in the browse pages (core.file_icons).
PDF_EXTENSIONS = frozenset({".pdf"})

# Variants and their longer side in pixels (SPEC 7).
GRID = "s256"
POSTER = "poster"
GRID_SIZE = 256
POSTER_SIZE = 640
GRID_QUALITY = 80
POSTER_QUALITY = 75
PREVIEW_QUALITY = 80
THUMBNAIL_VARIANTS = (GRID, POSTER)

# Photo previews, one variant per size: the size is in the key, so a stored preview always
# shows the size its name says. p1600 comes from earlier versions: still read, no longer made.
P512 = "p512"
P1024 = "p1024"
P1600 = "p1600"
PHOTO_PREVIEW_SIZES = {512: P512, 1024: P1024}
DEFAULT_PHOTO_SIZE = 512
# Largest first: the still a viewer shows when a content has more than one.
PHOTO_PREVIEWS = (P1600, P1024, P512)

# Preview clips: the first seconds of a video, at most CLIP_SHORT_SIDE pixels on the shorter
# side, one variant per length. clip480 is the 10-second clip, as made by earlier versions.
CLIP_10S = "clip480"
CLIP_5S = "clip480-5s"
CLIP_LENGTHS = {5: CLIP_5S, 10: CLIP_10S}
DEFAULT_CLIP_SECONDS = 5
# Longest first: the clip a viewer plays when a content has more than one.
CLIPS = (CLIP_10S, CLIP_5S)
CLIP_SHORT_SIDE = 480

PREVIEW_VARIANTS = PHOTO_PREVIEWS + CLIPS
VARIANTS = THUMBNAIL_VARIANTS + PREVIEW_VARIANTS

CLIP_MAX_BYTES = 20 * 1024 * 1024
CLIP_AUDIO_BITRATE = "96k"
CLIP_FILE = "clip.mp4"
AVCONVERT = "/usr/bin/avconvert"
AVCONVERT_PRESET = "Preset640x480"
# H.264 encoders tried in order: a user's own ffmpeg may be built without x264.
H264_ENCODERS = ("libx264", "libopenh264", "h264_mf", "h264_videotoolbox")

FROM_EXIF = "exif"
FROM_VIDEO = "video"
FROM_FILE = "file"

FFMPEG_TIMEOUT_S = 120
TOOL_TIMEOUT_S = FFMPEG_TIMEOUT_S
QUICK_LOOK = "/usr/bin/qlmanage"
MACOS = "darwin"
POSTER_AT_S = 1.0
TEXT_LIMIT = 100
EARLIEST_YEAR = 1900
SIXTEEN_BIT_TOP = 65535.0
TOO_LARGE = "the picture is too large to make a thumbnail safely"
NO_FFMPEG = "no ffmpeg on this computer to make video thumbnails"
HEIC_ON_MAC_ONLY = "HEIC thumbnails are made on macOS only"
NO_FFMPEG_CLIP = "no ffmpeg on this computer to make video preview clips"
NO_H264 = "ffmpeg could not make an H.264 clip (no H.264 encoder IceDepot can use)"
LIMITATIONS = (NO_FFMPEG, HEIC_ON_MAC_ONLY, NO_FFMPEG_CLIP)


def _run(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # noqa: S603 - fixed arguments, no shell
        command,
        capture_output=True,
        timeout=timeout,
        check=False,
        stdin=subprocess.DEVNULL,
        creationflags=NO_WINDOW,
    )


@dataclass(frozen=True)
class Tools:
    """The programs thumbnails may use. Tests give fakes; ``default_tools`` finds the real ones.

    ``system`` is ``sys.platform``. ``ffmpeg`` is the path of an ffmpeg the user installed,
    or None. ``run`` runs a command and returns its output.
    """

    system: str
    ffmpeg: str | None = None
    run: Callable[[list[str], float], subprocess.CompletedProcess[bytes]] = _run
    # The Python that renders PDF pages in a separate process (core.pdf_page).
    python: str = sys.executable


def find_ffmpeg() -> str | None:
    """The user's own ffmpeg: on the PATH, else the one from the optional ``video`` extra."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # optional extra, GPL: never a required dependency

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return None


def default_tools() -> Tools:
    """The tools of this computer. ffmpeg is looked for on Windows and Linux only."""
    if sys.platform == MACOS:
        return Tools(system=MACOS)
    return Tools(system=sys.platform, ffmpeg=find_ffmpeg())


@dataclass(frozen=True)
class Previews:
    """The previews an archive makes besides thumbnails (SPEC 4.2). Both on by default.

    ``photo_size`` is the longer side of photo previews (512 or 1024 pixels) and
    ``clip_seconds`` the length of video clips (5 or 10 seconds); any other value raises
    ValueError.
    """

    photos: bool = True
    clips: bool = True
    photo_size: int = DEFAULT_PHOTO_SIZE
    clip_seconds: int = DEFAULT_CLIP_SECONDS

    def __post_init__(self) -> None:
        if self.photo_size not in PHOTO_PREVIEW_SIZES:
            sizes = " or ".join(str(size) for size in PHOTO_PREVIEW_SIZES)
            raise ValueError(f"Photo previews are {sizes} pixels, not {self.photo_size}.")
        if self.clip_seconds not in CLIP_LENGTHS:
            lengths = " or ".join(str(length) for length in CLIP_LENGTHS)
            raise ValueError(f"Preview clips last {lengths} seconds, not {self.clip_seconds}.")

    @property
    def photo_variant(self) -> str:
        """The variant of the photo previews this archive makes."""
        return PHOTO_PREVIEW_SIZES[self.photo_size]

    @property
    def clip_variant(self) -> str:
        """The variant of the video clips this archive makes."""
        return CLIP_LENGTHS[self.clip_seconds]

    def describe(self, pictures: str = "photos") -> str:
        """The previews made, in words: ``512 px photos, 5-second video clips``.

        ``pictures`` names what gets the photo previews, such as ``photos and PDFs``.
        """
        parts = []
        if self.photos:
            parts.append(f"{self.photo_size} px {pictures}")
        if self.clips:
            parts.append(f"{self.clip_seconds}-second video clips")
        return ", ".join(parts)


ALL_PREVIEWS = Previews()
NO_PREVIEWS = Previews(photos=False, clips=False)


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
    while it was read. ``thumbnails`` holds every variant made, previews included.
    ``problem`` says why a thumbnail could not be made, ``preview_problem`` why a preview
    could not.
    """

    media: Media | None
    thumbnails: dict[str, bytes] = field(default_factory=dict)
    problem: str = ""
    preview_problem: str = ""


def kind_of(name: str) -> str:
    """``photo``, ``video`` or ``other``, by the file name's extension."""
    suffix = Path(name).suffix.lower()
    if suffix in PHOTO_EXTENSIONS:
        return PHOTO
    if suffix in VIDEO_EXTENSIONS:
        return VIDEO
    return OTHER


def is_pdf(name: str) -> bool:
    """Whether the file gets a thumbnail of its first page, by its extension."""
    return Path(name).suffix.lower() in PDF_EXTENSIONS


def has_thumbnail(name: str) -> bool:
    """Whether the archive makes a thumbnail of the file: photos, videos and PDFs."""
    return kind_of(name) != OTHER or is_pdf(name)


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_FIRST = datetime(1, 1, 1, tzinfo=UTC)
_LAST = datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)
_DATE_ERRORS = (OSError, OverflowError, ValueError)


def file_date(mtime_ns: int, zone: tzinfo | None = None) -> str:
    """A modified time as ISO 8601 text in this computer's time zone (or ``zone``).

    Such as ``2020-01-02T10:04:05+07:00``: the day matches the one the user sees for the file.
    Never raises. The time is counted from 1970 in UTC, not with the system's time functions,
    which refuse times before 1970 on Windows. When the computer cannot give its time zone's
    offset on that date, the offset it has today is used, and failing that, UTC.
    """
    try:
        moment = _EPOCH + timedelta(seconds=mtime_ns // 1_000_000_000)
    except OverflowError:
        moment = _FIRST if mtime_ns < 0 else _LAST
    if zone is not None:
        with contextlib.suppress(*_DATE_ERRORS):
            return moment.astimezone(zone).isoformat()
        return moment.isoformat()
    with contextlib.suppress(*_DATE_ERRORS):
        return _in_local_zone(moment).isoformat()
    with contextlib.suppress(*_DATE_ERRORS):
        return moment.astimezone(_zone_today()).isoformat()
    return moment.isoformat()


def _in_local_zone(moment: datetime) -> datetime:
    """``moment`` in this computer's time zone (kept apart so tests can make it fail)."""
    return moment.astimezone()


def _zone_today() -> tzinfo | None:
    """This computer's time zone offset now, as a fixed offset."""
    return datetime.now().astimezone().tzinfo


def prepare(
    path: Path,
    *,
    size: int,
    mtime_ns: int,
    tools: Tools | None = None,
    previews: Previews = ALL_PREVIEWS,
) -> Prepared:
    """Read the media metadata of one file and make its thumbnails and previews.

    ``size`` and ``mtime_ns`` are the values read when the file was hashed; a file that no
    longer has them gets nothing (its upload then reports it as changed). ``tools`` are the
    programs to use; by default, those of this computer. ``previews`` says which previews to
    make besides the thumbnails.
    """
    kind = kind_of(path.name)
    if not has_thumbnail(path.name):
        return Prepared(media=None)
    if not _unchanged(path, size, mtime_ns):
        return Prepared(media=None, problem="the file changed since it was hashed")
    tools = tools or default_tools()
    preview_problem = ""
    preview_size = previews.photo_size if previews.photos else None
    if kind == OTHER:
        media, thumbnails, problem = _pdf(path, tools, preview_size)
    elif kind == PHOTO and path.suffix.lower() in HEIF_EXTENSIONS:
        media, thumbnails, problem = _heif(path, tools, preview_size)
    elif kind == PHOTO:
        media, thumbnails, problem = _photo(path, preview_size)
    else:
        media, thumbnails, problem = _video(path, tools)
        if previews.clips:
            clip, preview_problem = make_clip(path, tools, previews.clip_seconds)
            if clip is not None:
                thumbnails = {**thumbnails, previews.clip_variant: clip}
    if kind != VIDEO and previews.photos and previews.photo_variant not in thumbnails:
        preview_problem = problem
    if not _unchanged(path, size, mtime_ns):
        return Prepared(media=None, problem="the file changed while its thumbnail was made")
    media = _with_file_date(media or Media(kind=kind), mtime_ns)
    return Prepared(
        media=media, thumbnails=thumbnails, problem=problem, preview_problem=preview_problem
    )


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
    return image.format not in _JPEGS and limit is not None and width * height > limit


def _photo(
    path: Path, preview_size: int | None = DEFAULT_PHOTO_SIZE
) -> tuple[Media, dict[str, bytes], str]:
    """A photo Pillow reads: its metadata, grid thumbnail and, with a ``preview_size``, its
    preview of at most that many pixels on the longer side."""
    media = Media(kind=PHOTO)
    try:
        with warnings.catch_warnings():
            # Checked below instead: Pillow only warns for pictures up to twice its limit.
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(path, formats=_FORMATS)
        with image:
            exif = image.getexif()
            media = _exif_media(exif)
            full_size = image.size
            if _too_large(image):
                width, height = _shown_size(full_size, exif.get(ExifTags.Base.Orientation))
                media = Media(**{**media.__dict__, "width": width, "height": height})
                return media, {}, TOO_LARGE
            if image.format in _JPEGS:
                # Decode at a reduced size: much faster for large JPEGs.
                largest = max(preview_size or 0, GRID_SIZE * 2)
                image.draft("RGB", (largest, largest))
            upright = ImageOps.exif_transpose(image)
            width, height = _shown_size(full_size, exif.get(ExifTags.Base.Orientation))
            media = Media(**{**media.__dict__, "width": width, "height": height})
            made = {GRID: _webp(upright, GRID_SIZE, GRID_QUALITY)}
            if preview_size:
                made[PHOTO_PREVIEW_SIZES[preview_size]] = _webp(
                    upright, preview_size, PREVIEW_QUALITY
                )
            return media, made, ""
    except Image.DecompressionBombError:
        return media, {}, TOO_LARGE
    except Exception as error:  # any decoder error: never stop the archive
        return media, {}, f"the picture cannot be read ({_short(error)})"


def _shown_size(size: tuple[int, int], orientation: object) -> tuple[int, int]:
    """Width and height as the photo is shown, from its full size (not a reduced draft)."""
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


def has_place(path: Path) -> bool | None:
    """Whether a photo says where it was taken. None when that is not known: for a video, or a
    photo that cannot be read. Reads the metadata only, not the picture."""
    if kind_of(path.name) != PHOTO:
        return None
    try:
        if path.suffix.lower() in HEIF_EXTENSIONS:
            exif = Image.Exif()
            exif.load(bmff.read_still(path).exif or b"")
        else:
            with Image.open(path) as image:
                exif = image.getexif()
        return _exif_media(exif).lat is not None
    except Exception:  # any decoder error: it is only not known
        return None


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


# HEIC photos and Quick Look


def _heif(
    path: Path, tools: Tools, preview_size: int | None = DEFAULT_PHOTO_SIZE
) -> tuple[Media, dict[str, bytes], str]:
    """A HEIC photo: metadata read from its boxes; a thumbnail on macOS only."""
    media = Media(kind=PHOTO)
    try:
        still = bmff.read_still(path)
    except (bmff.BoxError, OSError, ValueError) as error:
        return media, {}, f"the photo cannot be read ({_short(error)})"
    width, height = still.width, still.height
    if still.exif:
        exif = Image.Exif()
        try:
            exif.load(still.exif)
            media = _exif_media(exif)
            if not still.rotated and width and height:
                # No rotation box: the EXIF orientation says how the photo is shown.
                width, height = _shown_size((width, height), exif.get(ExifTags.Base.Orientation))
        except Exception:  # a damaged EXIF block: keep the size, use the file date
            media = Media(kind=PHOTO)
    media = Media(**{**media.__dict__, "width": width, "height": height})
    if tools.system != MACOS:
        return media, {}, HEIC_ON_MAC_ONLY
    size = max(preview_size or 0, GRID_SIZE * 2)
    picture, problem = _quick_look(path, size, tools, PHOTO, preview_size)
    if picture is None:
        return media, {}, problem
    return media, picture, ""


def _quick_look(
    path: Path, size: int, tools: Tools, kind: str = VIDEO, preview_size: int | None = None
) -> tuple[dict[str, bytes] | None, str]:
    """macOS Quick Look's thumbnail (upright, as the Finder shows it), as WebP variants.

    ``kind`` and ``preview_size`` say which variants to make, as for ``_variants``.

    ``qlmanage`` writes a PNG into a private temporary folder, removed right after; nothing
    is written next to the user's file.
    """
    with tempfile.TemporaryDirectory(prefix="icedepot-thumb-") as folder:
        command = [QUICK_LOOK, "-t", "-s", str(size), "-o", folder, str(path.resolve())]
        try:
            tools.run(command, TOOL_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return None, f"Quick Look took longer than {TOOL_TIMEOUT_S} seconds"
        except OSError as error:
            return None, f"Quick Look could not be started ({_short(error)})"
        made = sorted(Path(folder).glob("*.png"))
        if not made:
            return None, "macOS made no thumbnail for this file"
        try:
            with Image.open(made[0]) as image:
                image.load()
                return _variants(image, kind, preview_size), ""
        except Exception as error:
            return None, f"the thumbnail from macOS cannot be read ({_short(error)})"


def _variants(
    image: Image.Image, kind: str = VIDEO, preview_size: int | None = None
) -> dict[str, bytes]:
    """The grid thumbnail, and a video's poster or, with a ``preview_size``, a photo's
    preview of at most that many pixels on the longer side."""
    made = {GRID: _webp(image, GRID_SIZE, GRID_QUALITY)}
    if kind == VIDEO:
        made[POSTER] = _webp(image, POSTER_SIZE, POSTER_QUALITY)
    elif preview_size:
        made[PHOTO_PREVIEW_SIZES[preview_size]] = _webp(image, preview_size, PREVIEW_QUALITY)
    return made


# PDFs

PDF_PROBLEMS = {
    3: "the PDF cannot be read",
    4: "the PDF is protected by a password",
    5: "the PDF has no page",
}


def _pdf(
    path: Path, tools: Tools, preview_size: int | None = DEFAULT_PHOTO_SIZE
) -> tuple[Media, dict[str, bytes], str]:
    """A PDF: the grid thumbnail and, with a ``preview_size``, the preview of its first page.

    The page is drawn by ``core.pdf_page`` in a separate process with a time limit, so a
    damaged PDF never stops the archive. Its media record has kind ``other`` and no size.
    """
    media = Media(kind=OTHER)
    size = max(preview_size or 0, GRID_SIZE * 2)
    command = [tools.python, "-I", "-m", "icedepot.core.pdf_page", str(path.resolve()), str(size)]
    try:
        done = tools.run(command, TOOL_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return media, {}, f"the PDF page took longer than {TOOL_TIMEOUT_S} seconds to draw"
    except OSError as error:
        return media, {}, f"the PDF page could not be drawn ({_short(error)})"
    if done.returncode != 0 or not done.stdout:
        return media, {}, PDF_PROBLEMS.get(done.returncode, "the PDF page could not be drawn")
    try:
        with Image.open(io.BytesIO(done.stdout), formats=["PNG"]) as image:
            image.load()
            return media, _variants(image, PHOTO, preview_size), ""
    except Exception as error:
        return media, {}, f"the PDF page cannot be read ({_short(error)})"


# Videos


def _ffmpeg_frame(program: str, path: Path, at: float, tools: Tools) -> bytes:
    """One PNG frame ``at`` seconds in, upright as the video plays."""
    command = [
        program,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        # Local files and pipes only: never a network address (safety rule 5).
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        _VIDEO_FORMATS,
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
    return tools.run(command, FFMPEG_TIMEOUT_S).stdout


def _video(path: Path, tools: Tools) -> tuple[Media, dict[str, bytes], str]:
    """A video: metadata read from its boxes; a frame from Quick Look or the user's ffmpeg."""
    try:
        media = movie_media(bmff.read_movie(path))
    except (bmff.BoxError, OSError, ValueError):
        media = Media(kind=VIDEO)
    if tools.system == MACOS:
        picture, problem = _quick_look(path, POSTER_SIZE, tools)
        return (media, picture, "") if picture is not None else (media, {}, problem)
    if tools.ffmpeg is None:
        return media, {}, NO_FFMPEG
    try:
        frame = _ffmpeg_frame(tools.ffmpeg, path, POSTER_AT_S, tools)
        if not frame and (media.duration_s is None or media.duration_s < 2 * POSTER_AT_S):
            frame = _ffmpeg_frame(tools.ffmpeg, path, 0.0, tools)
    except subprocess.TimeoutExpired:
        return media, {}, f"ffmpeg took longer than {FFMPEG_TIMEOUT_S} seconds"
    except OSError as error:
        return media, {}, f"ffmpeg could not be started ({_short(error)})"
    if not frame:
        return media, {}, "ffmpeg found no picture in the video"
    try:
        with Image.open(io.BytesIO(frame)) as image:
            image.load()
            return media, _variants(image), ""
    except Exception as error:
        return media, {}, f"the video frame cannot be read ({_short(error)})"


# Preview clips


def make_clip(
    path: Path, tools: Tools, seconds: int = DEFAULT_CLIP_SECONDS
) -> tuple[bytes | None, str]:
    """An MP4 preview of a video's first ``seconds``, or None and the reason (SPEC 4.2).

    The clip is written by the tool into a private temporary folder of IceDepot's own, read,
    and the folder removed: an MP4 that starts playing at once needs a file it can seek in.
    """
    with tempfile.TemporaryDirectory(prefix="icedepot-clip-") as folder:
        if tools.system == MACOS:
            target = Path(folder) / CLIP_FILE
            problem = _avconvert_clip(path, target, tools, seconds)
        elif tools.ffmpeg is None:
            return None, NO_FFMPEG_CLIP
        else:
            target, problem = _ffmpeg_clip(tools.ffmpeg, path, Path(folder), tools, seconds)
        if problem:
            return None, problem
        return _checked_clip(target)


def _checked_clip(target: Path) -> tuple[bytes | None, str]:
    try:
        size = target.stat().st_size
    except OSError:
        return None, "no preview clip was made"
    if size == 0:
        return None, "the preview clip is empty"
    if size > CLIP_MAX_BYTES:
        return None, f"the preview clip is larger than {CLIP_MAX_BYTES // (1024 * 1024)} MB"
    data = target.read_bytes()
    if data[4:8] != b"ftyp":
        return None, "the preview clip is not an MP4 file"
    return data, ""


def _avconvert_clip(path: Path, target: Path, tools: Tools, seconds: int) -> str:
    """Apple's converter, part of macOS. Its sharing filter leaves location data out."""
    command = [
        AVCONVERT,
        "--preset",
        AVCONVERT_PRESET,
        "--source",
        str(path.resolve()),
        "--output",
        str(target),
        "--start",
        "0",
        "--duration",
        str(seconds),
    ]
    try:
        done = tools.run(command, TOOL_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return f"avconvert took longer than {TOOL_TIMEOUT_S} seconds"
    except OSError as error:
        return f"avconvert could not be started ({_short(error)})"
    if done.returncode != 0 or not target.exists():
        return "macOS could not make a preview clip of this video"
    return ""


# Scale so the shorter side is at most CLIP_SHORT_SIDE pixels, keeping even sizes (H.264).
_CLIP_SCALE = (
    f"scale=w='if(gte(iw,ih),-2,min({CLIP_SHORT_SIDE},iw))'"
    f":h='if(gte(iw,ih),min({CLIP_SHORT_SIDE},ih),-2)',setsar=1"
)


def _ffmpeg_clip_command(
    program: str, path: Path, target: Path, encoder: str, seconds: int
) -> list[str]:
    command = [
        program,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        # Local files and pipes only: never a network address (safety rule 5).
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        _VIDEO_FORMATS,
        "-t",
        str(seconds),
        "-i",
        f"file:{path.resolve()}",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        # No metadata: no creation date, place or device in the clip.
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-vf",
        _CLIP_SCALE,
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        encoder,
    ]
    if encoder == "libx264":
        command += ["-preset", "veryfast", "-crf", "28", "-profile:v", "main"]
    else:
        command += ["-b:v", "1200k"]
    command += [
        "-c:a",
        "aac",
        "-b:a",
        CLIP_AUDIO_BITRATE,
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        "-f",
        "mp4",
        f"file:{target}",
    ]
    return command


def _ffmpeg_clip(
    program: str, path: Path, folder: Path, tools: Tools, seconds: int
) -> tuple[Path, str]:
    """The clip from the user's ffmpeg, trying each H.264 encoder IceDepot knows.

    Each try writes its own file in IceDepot's private temporary ``folder``.
    """
    target = folder / CLIP_FILE
    for encoder in H264_ENCODERS:
        target = folder / f"clip-{encoder}.mp4"
        command = _ffmpeg_clip_command(program, path, target, encoder, seconds)
        try:
            done = tools.run(command, FFMPEG_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return target, (
                f"ffmpeg took longer than {FFMPEG_TIMEOUT_S} seconds to make the preview clip"
            )
        except OSError as error:
            return target, f"ffmpeg could not be started ({_short(error)})"
        if done.returncode == 0 and target.exists() and target.stat().st_size > 0:
            return target, ""
    return target, NO_H264


_ISO6709 = re.compile(r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)")


def movie_media(movie: bmff.Movie) -> Media:
    """Media metadata from what a video's boxes say."""
    tags = movie.tags
    created = movie.created.strftime("%Y-%m-%dT%H:%M:%SZ") if movie.created else None
    captured = _video_date(tags.get(bmff.CREATION_DATE)) or _video_date(created)
    make = _clean(tags.get(bmff.MAKE))
    model = _clean(tags.get(bmff.MODEL))
    camera = model if make and model and model.lower().startswith(make.lower()) else None
    camera = camera or _clean(" ".join(part for part in (make, model) if part))
    lat, lon = _iso6709(tags.get(bmff.LOCATION) or tags.get(bmff.USER_LOCATION) or "")
    return Media(
        kind=VIDEO,
        captured_at=captured,
        captured_from=FROM_VIDEO if captured else None,
        width=movie.width,
        height=movie.height,
        duration_s=movie.duration_s,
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
