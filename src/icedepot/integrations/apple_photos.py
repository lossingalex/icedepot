# SPDX-License-Identifier: Apache-2.0
"""The Photos library through osxphotos (macOS, optional extra ``apple-photos``).

osxphotos is imported only inside the functions here, never at module level, so the default
install works without it. Photos is only read, except adding archived items to an album.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from icedepot.core.photos_import import (
    EDITED_SUFFIX,
    Album,
    ExportError,
    PhotoItem,
    PhotosError,
)

# IceDepot is not on PyPI yet, so this installs from GitHub, as docs/guide/apple-photos.md says.
INSTALL = (
    'uv tool install --reinstall "icedepot[apple-photos] @ '
    'https://github.com/lossingalex/icedepot/archive/refs/heads/main.zip"'
)


class NotMacOS(PhotosError):
    """The import needs macOS."""


class MissingExtra(PhotosError):
    """osxphotos is not installed."""


def open_library() -> OsxPhotosLibrary:
    """Open the user's default Photos library. Raises PhotosError."""
    if sys.platform != "darwin":
        raise NotMacOS(
            "The Apple Photos import is for macOS. On Windows and Linux, archive a folder of "
            "exported photos with `icedepot archive`."
        )
    try:
        import osxphotos
    except ImportError as error:
        raise MissingExtra(
            "The Apple Photos import needs the apple-photos extra (osxphotos). Add it with the "
            f"line below, then run your command again.\n\n  {INSTALL}\n\n"
            "In a clone: uv sync --extra apple-photos"
        ) from error
    try:
        database = osxphotos.PhotosDB()
    except Exception as error:  # osxphotos raises many kinds of errors here
        raise PhotosError(
            f"Could not open the Photos library: {error}. In System Settings > Privacy & "
            "Security, give your terminal app Full Disk Access, then try again."
        ) from error
    return OsxPhotosLibrary(database)


class OsxPhotosLibrary:
    """``core.photos_import.PhotosLibrary`` over an osxphotos ``PhotosDB``."""

    def __init__(self, database: Any) -> None:
        self._database = database
        self._photos: dict[str, Any] | None = None

    def _by_uuid(self) -> dict[str, Any]:
        if self._photos is None:
            self._photos = {photo.uuid: photo for photo in self._database.photos()}
        return self._photos

    def albums(self) -> list[Album]:
        return [
            Album(name=str(album.title), count=len(album.photos))
            for album in self._database.album_info
            if album.title
        ]

    def items(self) -> list[PhotoItem]:
        return [
            PhotoItem(
                uuid=str(photo.uuid),
                filename=str(photo.original_filename or photo.filename),
                taken=photo.date,
                size=_export_size(photo),
                live=bool(photo.live_photo),
                edited=bool(photo.hasadjustments),
                cloud_only=bool(photo.ismissing),
                albums=tuple(str(name) for name in photo.albums),
                has_raw=bool(photo.has_raw),
                burst=_hidden_frames(photo),
            )
            for photo in self._by_uuid().values()
        ]

    def export(self, item: PhotoItem, folder: Path, stem: str, *, edited: bool) -> list[Path]:
        from osxphotos._constants import SIDECAR_XMP
        from osxphotos.photoexporter import ExportOptions, PhotoExporter

        photo = self._by_uuid().get(item.uuid)
        if photo is None:
            raise ExportError("the item is no longer in the Photos library")
        exporter = PhotoExporter(photo)
        written: list[Path] = []
        versions = [(f"{stem}{Path(item.filename).suffix}", False)]
        if edited and item.edited:
            suffix = Path(photo.path_edited).suffix if photo.path_edited else ".jpeg"
            versions.append((f"{stem}{EDITED_SUFFIX}{suffix}", True))
        for filename, is_edited in versions:
            options = ExportOptions(
                download_missing=True,
                edited=is_edited,
                live_photo=True,
                # The edits Photos applies to the original, as a small .AAE file beside it.
                export_aae=not is_edited,
                overwrite=False,
                # The RAW file of a RAW+JPEG pair, beside the original with the same stem.
                raw_photo=not is_edited,
                sidecar=SIDECAR_XMP if not is_edited else 0,
            )
            try:
                results = exporter.export(str(folder), filename=filename, options=options)
            except Exception as error:  # osxphotos raises many kinds of errors here
                raise ExportError(f"Photos could not export it: {error}") from error
            if results.error:
                raise ExportError(f"Photos could not export it: {results.error}")
            written += [
                Path(path)
                for path in [
                    *results.exported,
                    *results.sidecar_xmp_written,
                    *results.aae_written,
                ]
            ]
        # osxphotos names an .AAE file twice, in `exported` and in `aae_written`.
        return list(dict.fromkeys(written))

    def add_to_album(self, uuids: Sequence[str], album: str) -> list[str]:
        """Add the items with ``PhotosAlbum.update``, then read the album back.

        ``update`` skips shared and unsaved "Shared with you" items without a word and only
        logs other failures, so the album is read back: the uuids not in it are returned.
        The ids are read with one AppleScript call. ``PhotosAlbum.photos`` makes one call more
        for each item of the album, which holds every item imported so far, and fails when one
        of them is gone.
        """
        from osxphotos.photosalbum import PhotosAlbum
        from photoscript.script_loader import run_script

        photos = [self._by_uuid()[uuid] for uuid in uuids if uuid in self._by_uuid()]
        try:
            target = PhotosAlbum(album)
            target.update(photos)
            present = {_short_uuid(one) for one in run_script(_ALBUM_ITEMS, target.album.id)}
        except Exception as error:  # AppleScript errors come in many kinds
            raise PhotosError(
                f"Could not add the items to the album {album!r}: {error}. If Photos asked for "
                "permission, allow your terminal app in System Settings > Privacy & Security > "
                "Automation."
            ) from error
        return [uuid for uuid in uuids if _short_uuid(uuid) not in present]


# The photoscript handler that returns the ids of an album's items (spelled so in photoscript).
_ALBUM_ITEMS = "albumPhotes"

# A RAW file is often 3 to 6 times the size of its JPEG. When the RAW is not on this Mac
# (iCloud), its size is guessed on the high side, so a chunk does not fill the disk.
RAW_SIZE_GUESS = 6


def _export_size(photo: Any) -> int:
    """The bytes an export of ``photo`` writes: the original, plus the RAW file of a RAW+JPEG
    pair (its size on disk, or ``RAW_SIZE_GUESS`` times the original when not downloaded)."""
    size = int(photo.original_filesize or 0)
    if not photo.has_raw:
        return size
    raw = photo.path_raw
    if raw:
        try:
            return size + os.path.getsize(raw)  # a stat only: the library is never changed
        except OSError:
            pass
    return size + RAW_SIZE_GUESS * size


def _hidden_frames(photo: Any) -> bool:
    """Whether ``photo`` is a burst with frames ``PhotosDB.photos()`` leaves out."""
    if not photo.burst:
        return False
    return not all(_shown(frame) for frame in photo.burst_photos)


def _shown(frame: Any) -> bool:
    """Whether ``PhotosDB.photos()`` returns this burst frame: selected by the user, the key
    frame, or a burst pick type of 0 (osxphotos 0.78.3, ``PhotosDB.photos``). The pick type
    has no public property; when it cannot be read, the frame counts as hidden."""
    if frame.burst_selected or frame.burst_key:
        return True
    info = getattr(frame, "_info", None)
    return isinstance(info, dict) and info.get("burstPickType") == 0


def _short_uuid(uuid: object) -> str:
    """A Photos uuid without the ``/L0/001`` suffix that AppleScript ids can carry."""
    return str(uuid).split("/", 1)[0]
