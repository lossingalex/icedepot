# SPDX-License-Identifier: Apache-2.0
"""A fake Photos library for the Apple Photos import tests: no osxphotos, no Mac."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from icedepot.core.photos_import import (
    EDITED_SUFFIX,
    Album,
    ExportError,
    PhotoItem,
    PhotosError,
)


def item(
    uuid: str,
    filename: str = "IMG_0001.HEIC",
    taken: str = "2019-07-14T10:00:00",
    *,
    size: int = 100,
    live: bool = False,
    edited: bool = False,
    cloud_only: bool = False,
    albums: tuple[str, ...] = (),
    has_raw: bool = False,
    burst: bool = False,
) -> PhotoItem:
    return PhotoItem(
        uuid=uuid,
        filename=filename,
        taken=datetime.fromisoformat(taken),
        size=size,
        live=live,
        edited=edited,
        cloud_only=cloud_only,
        albums=albums,
        has_raw=has_raw,
        burst=burst,
    )


class FakeLibrary:
    """Writes made-up files the way the osxphotos adapter names them."""

    def __init__(
        self,
        items: list[PhotoItem],
        albums: list[Album] | None = None,
        *,
        broken: set[str] | None = None,
        no_video: set[str] | None = None,
        no_raw: set[str] | None = None,
        no_edited: set[str] | None = None,
        album_error: str | None = None,
        refused: set[str] | None = None,
    ) -> None:
        self._items = items
        self._albums = albums if albums is not None else []
        self.broken = broken or set()
        self.no_video = no_video or set()
        self.no_raw = no_raw or set()
        self.no_edited = no_edited or set()
        self.album_error = album_error
        self.refused = refused or set()  # items Photos does not let into an album
        self.exported: list[str] = []
        self.added: dict[str, list[str]] = {}

    def albums(self) -> list[Album]:
        return list(self._albums)

    def items(self) -> list[PhotoItem]:
        return list(self._items)

    def export(self, item: PhotoItem, folder: Path, stem: str, *, edited: bool) -> list[Path]:
        if item.uuid in self.broken:
            raise ExportError("the original could not be downloaded from iCloud")
        self.exported.append(item.uuid)
        suffix = Path(item.filename).suffix
        written = [folder / f"{stem}{suffix}", folder / f"{stem}{suffix}.xmp"]
        if item.live and item.uuid not in self.no_video:
            written.append(folder / f"{stem}.mov")
        if item.has_raw and item.uuid not in self.no_raw:
            written.append(folder / f"{stem}.CR2")
        if item.edited:
            written.append(folder / f"{stem}.AAE")
        if edited and item.edited and item.uuid not in self.no_edited:
            written.append(folder / f"{stem}{EDITED_SUFFIX}.jpeg")
        for path in written:
            with path.open("xb") as handle:  # never over a file, like the adapter
                handle.write(f"{item.uuid}:{path.name}".encode())
        return written

    def add_to_album(self, uuids: Sequence[str], album: str) -> list[str]:
        if self.album_error:
            raise PhotosError(self.album_error)
        taken = [uuid for uuid in uuids if uuid not in self.refused]
        self.added.setdefault(album, []).extend(taken)
        self._items = [
            replace(one, albums=(*one.albums, album)) if one.uuid in taken else one
            for one in self._items
        ]
        return [uuid for uuid in uuids if uuid in self.refused]
