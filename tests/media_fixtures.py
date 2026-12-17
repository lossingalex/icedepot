# SPDX-License-Identifier: Apache-2.0
"""Photos and videos made for tests: generated pictures, never real ones (no personal data).

Videos are made with the ffmpeg program bundled with imageio-ffmpeg, from its built-in test
pattern, so no fixture file is stored in the repository.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import ExifTags, Image


def photo(
    path: Path,
    size: tuple[int, int] = (400, 300),
    *,
    taken: str | None = None,
    offset: str | None = None,
    orientation: int | None = None,
    camera: tuple[str, str] | None = None,
    lens: str | None = None,
    gps: tuple[tuple[float, float, float], str, tuple[float, float, float], str] | None = None,
    plain_date: str | None = None,
) -> Path:
    """A picture in the format of the file's extension, with the EXIF values given."""
    path.parent.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    if orientation is not None:
        exif[ExifTags.Base.Orientation] = orientation
    if camera is not None:
        exif[ExifTags.Base.Make], exif[ExifTags.Base.Model] = camera
    if plain_date is not None:
        exif[ExifTags.Base.DateTime] = plain_date
    details = exif.get_ifd(ExifTags.IFD.Exif)
    if taken is not None:
        details[ExifTags.Base.DateTimeOriginal] = taken
    if offset is not None:
        details[ExifTags.Base.OffsetTimeOriginal] = offset
    if lens is not None:
        details[ExifTags.Base.LensModel] = lens
    if gps is not None:
        info = exif.get_ifd(ExifTags.IFD.GPSInfo)
        info[ExifTags.GPS.GPSLatitude], info[ExifTags.GPS.GPSLatitudeRef] = gps[0], gps[1]
        info[ExifTags.GPS.GPSLongitude], info[ExifTags.GPS.GPSLongitudeRef] = gps[2], gps[3]
    image = Image.new("RGB", size, (30, 120, 200))
    if path.suffix.lower() in (".heic", ".heif"):
        from pillow_heif import register_heif_opener

        register_heif_opener()
    given = (taken, offset, orientation, camera, lens, gps, plain_date)
    if any(value is not None for value in given):
        image.save(path, exif=exif)
    else:
        image.save(path)
    return path


def video(
    path: Path,
    size: tuple[int, int] = (1920, 1080),
    seconds: float = 3,
    *,
    created: str | None = None,
    sound: bool = False,
) -> Path:
    """A short H.264 video of the ffmpeg test pattern, with ``creation_time`` if given.

    With ``sound``, it also has a sine tone in AAC.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-y",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size={size[0]}x{size[1]}:rate=10:duration={seconds}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
    ]
    if sound:
        command[-4:-4] = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
        command += ["-c:a", "aac", "-shortest"]
    if created is not None:
        command += ["-metadata", f"creation_time={created}"]
    subprocess.run([*command, str(path)], check=True, capture_output=True)  # noqa: S603
    return path
