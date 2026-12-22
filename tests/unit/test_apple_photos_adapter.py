# SPDX-License-Identifier: Apache-2.0
"""The osxphotos adapter (specs/apple-photos-import), against a fake osxphotos module.

Only the calls IceDepot makes are faked; the real osxphotos is not tried here (no Mac).
"""

from __future__ import annotations

import sys
import types
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from icedepot.core.photos_import import EDITED_SUFFIX, ExportError, PhotosError
from icedepot.integrations import apple_photos


class Photo:
    def __init__(self, uuid: str, **values: Any) -> None:
        self.uuid = uuid
        self.original_filename = values.get("original_filename", "IMG_0001.HEIC")
        self.filename = "ABC.heic"
        self.date = datetime(2019, 7, 14, 10, tzinfo=UTC)
        self.original_filesize = values.get("size", 2000)
        self.live_photo = values.get("live", True)
        self.hasadjustments = values.get("edited", False)
        self.ismissing = values.get("missing", False)
        self.albums = ["Trips"]
        self.path_edited = values.get("path_edited")
        self.has_raw = values.get("has_raw", False)
        self.burst = values.get("burst", False)
        self.burst_photos = values.get("burst_photos", [])
        self.burst_selected = values.get("burst_selected", False)
        self.burst_key = values.get("burst_key", False)
        self.path_raw = values.get("path_raw")
        if "pick" in values:
            self._info = {"burstPickType": values["pick"]}


class Database:
    def __init__(self, photos: list[Photo]) -> None:
        self._photos = photos
        self.album_info = [
            types.SimpleNamespace(title="Trips", photos=photos),
            types.SimpleNamespace(title=None, photos=[]),
        ]

    def photos(self) -> list[Photo]:
        return self._photos


class Results:
    def __init__(
        self, exported: list[str], xmp: list[str], error: list[Any], aae: list[str] | None = None
    ) -> None:
        self.exported = exported
        self.sidecar_xmp_written = xmp
        self.aae_written = aae or []
        self.error = error


@pytest.fixture
def fake_osxphotos(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {"exports": [], "albums": [], "scripts": []}
    root = types.ModuleType("osxphotos")
    constants = types.ModuleType("osxphotos._constants")
    constants.SIDECAR_XMP = 2  # type: ignore[attr-defined]
    exporter_module = types.ModuleType("osxphotos.photoexporter")
    album_module = types.ModuleType("osxphotos.photosalbum")

    class ExportOptions:
        def __init__(self, **options: Any) -> None:
            self.options = options

    class PhotoExporter:
        def __init__(self, photo: Photo) -> None:
            self.photo = photo

        def export(self, dest: str, filename: str, options: ExportOptions) -> Results:
            calls["exports"].append((dest, filename, options.options))
            if calls.get("raise"):
                raise RuntimeError("AppleScript timed out")
            if calls.get("error"):
                return Results([], [], [(filename, "download failed")])
            stem = Path(filename).stem
            files = [f"{dest}/{filename}"]
            if options.options["live_photo"]:
                files.append(f"{dest}/{stem}.mov")
            xmp = [f"{dest}/{filename}.xmp"] if options.options["sidecar"] else []
            aae = []
            if options.options["export_aae"] and self.photo.hasadjustments:
                aae = [f"{dest}/{stem}.AAE"]
            return Results(files + aae, xmp, [], aae)  # like osxphotos, in both lists

    class PhotosAlbum:
        """Only the names osxphotos 0.78.3 has (tests/unit/test_osxphotos_names.py)."""

        def __init__(self, name: str) -> None:
            self.name = name
            self.album = types.SimpleNamespace(id=f"{name}/L0/040")

        def update(self, photos: list[Photo]) -> None:
            if calls.get("album_fails"):
                raise RuntimeError("not allowed")
            # Like osxphotos: shared items are skipped without a word.
            kept = [photo.uuid for photo in photos if photo.uuid not in calls.get("shared", ())]
            calls["albums"].append((self.name, kept))

    def run_script(name: str, *args: Any) -> list[str]:
        calls["scripts"].append((name, *args))
        assert name == "albumPhotes"
        return [
            f"{uuid}/L0/001"
            for album, uuids in calls["albums"]
            if args == (f"{album}/L0/040",)
            for uuid in uuids
        ]

    loader_module = types.ModuleType("photoscript.script_loader")
    loader_module.run_script = run_script  # type: ignore[attr-defined]

    exporter_module.ExportOptions = ExportOptions  # type: ignore[attr-defined]
    exporter_module.PhotoExporter = PhotoExporter  # type: ignore[attr-defined]
    album_module.PhotosAlbum = PhotosAlbum  # type: ignore[attr-defined]
    photos = [
        Photo("u1", edited=True, path_edited="/lib/edited/u1.jpeg"),
        Photo("u2", live=False, original_filename=None, missing=True, edited=True),
    ]
    root.PhotosDB = lambda: Database(photos)  # type: ignore[attr-defined]
    for name, module in {
        "osxphotos": root,
        "osxphotos._constants": constants,
        "osxphotos.photoexporter": exporter_module,
        "osxphotos.photosalbum": album_module,
        "photoscript": types.ModuleType("photoscript"),
        "photoscript.script_loader": loader_module,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(apple_photos.sys, "platform", "darwin")
    return calls


def test_items_and_albums(fake_osxphotos: dict[str, Any]) -> None:
    library = apple_photos.open_library()
    assert [(a.name, a.count) for a in library.albums()] == [("Trips", 2)]
    first, second = library.items()
    assert (first.uuid, first.filename, first.size, first.live, first.edited) == (
        "u1",
        "IMG_0001.HEIC",
        2000,
        True,
        True,
    )
    assert (second.filename, second.cloud_only, second.live) == ("ABC.heic", True, False)
    assert first.albums == ("Trips",)


def test_export_original_live_video_sidecar_and_edited(
    fake_osxphotos: dict[str, Any], tmp_path: Path
) -> None:
    library = apple_photos.open_library()
    first, second = library.items()
    written = library.export(first, tmp_path, "IMG_0001 (2)", edited=True)
    assert [path.name for path in written] == [
        "IMG_0001 (2).HEIC",
        "IMG_0001 (2).mov",
        "IMG_0001 (2).AAE",
        "IMG_0001 (2).HEIC.xmp",
        f"IMG_0001 (2){EDITED_SUFFIX}.jpeg",
        f"IMG_0001 (2){EDITED_SUFFIX}.mov",
    ]
    original, edited = fake_osxphotos["exports"]
    assert original[2] == {
        "download_missing": True,
        "edited": False,
        "export_aae": True,
        "live_photo": True,
        "overwrite": False,
        "raw_photo": True,
        "sidecar": 2,
    }
    assert edited[2]["edited"] is True and edited[2]["sidecar"] == 0
    assert edited[2]["export_aae"] is False
    library.export(second, tmp_path, "ABC", edited=True)
    assert fake_osxphotos["exports"][-1][1] == f"ABC{EDITED_SUFFIX}.jpeg"


def test_export_errors(fake_osxphotos: dict[str, Any], tmp_path: Path) -> None:
    library = apple_photos.open_library()
    first = library.items()[0]
    fake_osxphotos["error"] = True
    with pytest.raises(ExportError, match="download failed"):
        library.export(first, tmp_path, "IMG_0001", edited=False)
    fake_osxphotos["raise"] = True
    with pytest.raises(ExportError, match="AppleScript timed out"):
        library.export(first, tmp_path, "IMG_0001", edited=False)
    gone = type(first)(**{**first.__dict__, "uuid": "gone"})
    with pytest.raises(ExportError, match="no longer in the Photos library"):
        library.export(gone, tmp_path, "IMG_0001", edited=False)


def test_add_to_album(fake_osxphotos: dict[str, Any]) -> None:
    library = apple_photos.open_library()
    # "missing" is no longer in the library: it is not added, and is returned.
    assert library.add_to_album(["u2", "missing", "u1"], "IceDepot: archived") == ["missing"]
    assert fake_osxphotos["albums"] == [("IceDepot: archived", ["u2", "u1"])]
    fake_osxphotos["album_fails"] = True
    with pytest.raises(PhotosError, match=r"not allowed.*Automation"):
        library.add_to_album(["u1"], "IceDepot: archived")


def test_reading_a_large_album_back_is_one_call(fake_osxphotos: dict[str, Any]) -> None:
    album = "IceDepot: archived"
    earlier = [f"old{number}" for number in range(5000)]
    fake_osxphotos["albums"].append((album, earlier))
    library = apple_photos.open_library()
    assert library.add_to_album(["u1", "u2"], album) == []
    assert fake_osxphotos["scripts"] == [("albumPhotes", f"{album}/L0/040")]


def test_items_photos_does_not_take_are_returned(fake_osxphotos: dict[str, Any]) -> None:
    fake_osxphotos["shared"] = {"u1"}
    library = apple_photos.open_library()
    assert library.add_to_album(["u1", "u2"], "IceDepot: archived") == ["u1"]


def test_raw_photo_exported_with_the_original_only(
    fake_osxphotos: dict[str, Any], tmp_path: Path
) -> None:
    library = apple_photos.open_library()
    first, _second = library.items()
    library.export(first, tmp_path, "IMG_0001", edited=True)
    original, edited = fake_osxphotos["exports"]
    assert original[2]["raw_photo"] is True
    assert edited[2]["raw_photo"] is False


def test_raw_pairs_and_bursts_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    hidden = Photo("hidden", burst=True, pick=2)  # BURST_NOT_SELECTED
    picked = Photo("picked", burst=True, burst_selected=True, pick=8)
    loose = Photo("loose", burst=True, pick=0)  # PhotosDB.photos() returns these too
    unknown = Photo("unknown", burst=True)  # no pick type to read: counts as hidden
    database = Database(
        [
            Photo("pair", has_raw=True),
            Photo("key", burst=True, burst_key=True, burst_photos=[hidden, picked]),
            Photo("chosen", burst=True, burst_selected=True, burst_photos=[picked]),
            Photo("loosekey", burst=True, burst_key=True, burst_photos=[loose, picked]),
            Photo("oddkey", burst=True, burst_key=True, burst_photos=[unknown]),
            Photo("plain"),
        ]
    )
    library = apple_photos.OsxPhotosLibrary(database)
    found = {one.uuid: one for one in library.items()}
    assert found["pair"].has_raw and not found["pair"].burst
    assert found["key"].burst  # one frame is neither selected nor the key: hidden
    assert not found["chosen"].burst  # every other frame was picked: none hidden
    assert not found["loosekey"].burst  # pick type 0 is shown, as in osxphotos
    assert found["oddkey"].burst
    assert not found["plain"].burst and not found["plain"].has_raw


def test_raw_pairs_count_the_raw_file_in_their_size(tmp_path: Path) -> None:
    raw = tmp_path / "IMG_0002.CR2"
    raw.write_bytes(b"r" * 9000)
    database = Database(
        [
            Photo("local", has_raw=True, size=2000, path_raw=str(raw)),
            Photo("icloud", has_raw=True, size=2000),  # path_raw is None until downloaded
            Photo("gone", has_raw=True, size=2000, path_raw=str(tmp_path / "missing.CR2")),
            Photo("plain", size=2000),
        ]
    )
    found = {one.uuid: one for one in apple_photos.OsxPhotosLibrary(database).items()}
    guess = 2000 + apple_photos.RAW_SIZE_GUESS * 2000
    assert found["local"].size == 11000
    assert found["icloud"].size == guess
    assert found["gone"].size == guess
    assert found["plain"].size == 2000
