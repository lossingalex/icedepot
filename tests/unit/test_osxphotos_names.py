# SPDX-License-Identifier: Apache-2.0
"""Every osxphotos name the Photos adapter uses exists in the installed osxphotos.

specs/quality-checks: run by the macOS workflow with the `apple-photos` extra; skipped
elsewhere. Only imports osxphotos and looks at its classes: no Photos library is opened.
"""

from __future__ import annotations

import dataclasses
import inspect
from pathlib import Path

import pytest

from icedepot.integrations.apple_photos import _ALBUM_ITEMS

osxphotos = pytest.importorskip("osxphotos")


def test_modules_and_constants() -> None:
    from osxphotos import _constants, photoexporter, photosalbum

    assert hasattr(osxphotos, "PhotosDB")
    assert hasattr(_constants, "SIDECAR_XMP")
    # apple_photos._shown reads the raw burst pick type: 0 is a frame photos() shows.
    assert _constants.BURST_PICK_TYPE_NONE == 0
    assert hasattr(photoexporter, "ExportOptions")
    assert hasattr(photoexporter, "PhotoExporter")
    assert hasattr(photosalbum, "PhotosAlbum")


def test_library_and_photo_names() -> None:
    from osxphotos.photoinfo import PhotoInfo

    assert callable(osxphotos.PhotosDB.photos)
    assert isinstance(inspect.getattr_static(osxphotos.PhotosDB, "album_info"), property)
    for name in (
        "uuid",
        "original_filename",
        "filename",
        "date",
        "original_filesize",
        "live_photo",
        "hasadjustments",
        "ismissing",
        "albums",
        "path_edited",
        "has_raw",
        "path_raw",
        "burst",
        "burst_photos",
        "burst_selected",
        "burst_key",
    ):
        assert hasattr(PhotoInfo, name), name


def test_export_names() -> None:
    from osxphotos.photoexporter import ExportOptions, ExportResults, PhotoExporter

    fields = {field.name for field in dataclasses.fields(ExportOptions)}
    used = {"download_missing", "edited", "live_photo", "overwrite", "raw_photo", "sidecar"}
    used |= {"export_aae"}
    assert used <= fields, used - fields
    parameters = inspect.signature(PhotoExporter.export).parameters
    assert {"dest", "filename", "options"} <= set(parameters)
    results = ExportResults()
    for name in ("exported", "sidecar_xmp_written", "aae_written", "error"):
        assert hasattr(results, name), name


def test_album_names() -> None:
    from osxphotos.photosalbum import PhotosAlbum
    from photoscript import script_loader

    assert callable(PhotosAlbum.update)
    assert "name" in inspect.signature(PhotosAlbum.__init__).parameters
    # apple_photos.add_to_album reads the ids of the album `PhotosAlbum.album` in one call.
    assert "self.album = " in inspect.getsource(PhotosAlbum.__init__)
    assert callable(script_loader.run_script)
    script = Path(script_loader.__file__).with_name("photoscript.applescript")
    assert f"on {_ALBUM_ITEMS}(id_)" in script.read_text(encoding="utf-8")
