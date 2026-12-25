# SPDX-License-Identifier: Apache-2.0
"""`icedepot photos` (specs/apple-photos-import). Fake library, moto, temporary folders."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.cli import photos
from icedepot.core import auth, catalog, config, health, photos_import, rules, status, storage
from icedepot.core.photos_import import ARCHIVED_ALBUM, GB, Album
from icedepot.integrations import apple_photos
from tests import fakes
from tests.photos_fakes import FakeLibrary, item
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

runner = CliRunner()


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        emulate_checksums(boto_session)
        yield boto_session


def ready(
    monkeypatch: pytest.MonkeyPatch,
    session: boto3.Session,
    results: list[health.Result] | None = None,
) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok() if results is None else results)
    monkeypatch.setattr(status, "overview", lambda: overview)


def use(monkeypatch: pytest.MonkeyPatch, library: FakeLibrary, free: int = 100 * GB) -> FakeLibrary:
    monkeypatch.setattr(photos, "open_library", lambda: library)
    monkeypatch.setattr(photos, "disk_free", lambda _path: free)
    return library


def run(*args: str, answer: str | None = None) -> Any:
    return runner.invoke(cli.app, ["photos", *args], input=answer)


def staging() -> Path:
    return config.data_dir() / photos_import.STAGING_FOLDER


def library_sample(**options: Any) -> FakeLibrary:
    return FakeLibrary(
        [
            item("live", "IMG_0001.HEIC", "2019-07-14T10:00:00", live=True, albums=("Trips",)),
            item("plain", "IMG_0002.JPG", "2019-07-14T11:00:00", albums=("Trips",)),
            item("cloud", "IMG_0003.JPG", "2020-01-02T09:00:00", cloud_only=True),
            item("done", "IMG_0000.JPG", "2018-01-01T09:00:00", albums=(ARCHIVED_ALBUM,)),
        ],
        [Album("Trips", 2), Album("Family", 0), Album(ARCHIVED_ALBUM, 1)],
        **options,
    )


def test_off_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apple_photos.sys, "platform", "linux")
    result = run("import", "--dry-run")
    assert result.exit_code == 1
    assert "The Apple Photos import is for macOS" in result.output
    assert "Nothing was exported and nothing was changed." in result.output
    assert not staging().exists()


def test_extra_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apple_photos.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "osxphotos", None)
    result = run("albums")
    assert result.exit_code == 1
    assert "apple-photos extra" in result.output
    # One line to copy, the one of the guide, which works while IceDepot is not on PyPI.
    guide = Path(__file__).parents[2] / "docs" / "guide" / "apple-photos.md"
    [install] = re.findall(r"^uv tool install .*$", guide.read_text(encoding="utf-8"), re.M)
    assert f"\n  {install}\n" in result.output
    assert "uvx" not in result.output


def test_library_that_cannot_open(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken:
        @staticmethod
        def PhotosDB() -> None:
            raise RuntimeError("no access")

    monkeypatch.setattr(apple_photos.sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "osxphotos", Broken)
    result = run("albums")
    assert result.exit_code == 1
    assert "Could not open the Photos library: no access" in result.output
    assert "Full Disk Access" in result.output


def test_albums(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, library_sample())
    result = run("albums")
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        "Family: 0 items",
        f"{ARCHIVED_ALBUM}: 1 item",
        "Trips: 2 items",
    ]
    use(monkeypatch, FakeLibrary([]))
    assert "no album" in run("albums").output


def test_dry_run_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    library = use(monkeypatch, library_sample())
    result = run("import", "--dry-run")
    assert result.exit_code == 0, result.output
    assert "Selected: 3 items, about 300 bytes, of which 1 Live Photo" in result.output
    assert "and 1 only in iCloud" in result.output
    assert "This chunk: 3 items" in result.output
    assert "Dry run: nothing was exported" in result.output
    assert library.exported == [] and library.added == {}
    assert not staging().exists()


def test_nothing_to_import(monkeypatch: pytest.MonkeyPatch) -> None:
    use(monkeypatch, library_sample())
    result = run("import", "--from", "2024-01-01")
    assert result.exit_code == 0, result.output
    assert "No item to import" in result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--album", "Nowhere"], "no album named 'Nowhere'"),
        (["--from", "14/07/2019"], "--from takes a date such as 2019-07-14"),
        (["--collection", "a/b"], "A collection name cannot hold"),
    ],
)
def test_refusals_export_nothing(
    monkeypatch: pytest.MonkeyPatch, args: list[str], message: str
) -> None:
    library = use(monkeypatch, library_sample())
    result = run("import", *args)
    assert result.exit_code == 1
    assert message in result.output
    assert library.exported == []
    assert not staging().exists()


def test_disk_too_full(monkeypatch: pytest.MonkeyPatch) -> None:
    library = use(monkeypatch, library_sample(), free=GB)
    result = run("import")
    assert result.exit_code == 1
    assert "this chunk needs 1.0 GB (the chunk plus 1 GB)" in result.output
    assert library.exported == []


def test_staging_inside_a_photos_library(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    library = use(monkeypatch, library_sample())
    inside = tmp_path / "Photos Library.photoslibrary" / "staging"
    result = run("import", "--staging", str(inside))
    assert result.exit_code == 1
    assert "inside a Photos library" in result.output
    assert not inside.exists() and library.exported == []


def test_not_signed_in_exports_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION, None)
    monkeypatch.setattr(status, "overview", lambda: status.Overview(connection, []))
    library = use(monkeypatch, library_sample())
    result = run("import", "--yes")
    assert result.exit_code == 1
    assert library.exported == []


def test_import_archives_and_fills_the_album(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    library = use(monkeypatch, library_sample())
    result = run("import", "--yes")
    assert result.exit_code == 0, result.output
    assert "[1/3] IMG_0001.HEIC: exported" in result.output
    s3 = session.client("s3")
    for key in (
        "data/apple-photos/2019/2019-07-14/IMG_0001.HEIC",
        "data/apple-photos/2019/2019-07-14/IMG_0001.mov",
        "data/apple-photos/2019/2019-07-14/IMG_0001.HEIC.xmp",
        "data/apple-photos/2020/2020-01-02/IMG_0003.JPG",
    ):
        assert storage.head(s3, BUCKET, key) is not None, key
    assert library.added == {ARCHIVED_ALBUM: ["live", "plain", "cloud"]}
    assert f'Added 3 items to the Photos album "{ARCHIVED_ALBUM}".' in result.output
    assert "IceDepot never deletes them." in result.output
    assert "Removed 7 exported files from the staging folder" in result.output
    assert "The originals stay in Photos." in result.output
    assert list(staging().iterdir()) == []
    assert "is empty, so it was removed too" in result.output
    assert {one.uuid for one in library.items()} == {"live", "plain", "cloud", "done"}
    with catalog.open_read_only() as cat:
        assert cat.object_count() == 7

    again = run("import", "--yes")
    assert again.exit_code == 0, again.output
    assert "No item to import" in again.output
    assert library.exported == ["live", "plain", "cloud"]


def test_half_live_photo_and_failed_export_stay_out_of_the_album(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session, tmp_path: Path
) -> None:
    ready(monkeypatch, session)
    library = use(monkeypatch, library_sample(broken={"cloud"}, no_video={"live"}))
    result = run("import", "--yes", "--staging", str(tmp_path / "stage"))
    assert result.exit_code == 1, result.output
    assert library.added == {ARCHIVED_ALBUM: ["plain"]}
    assert "Not added to the album (2 items, keep them in Photos):" in result.output
    assert "IMG_0001.HEIC: the video of this Live Photo was not exported" in result.output
    assert "IMG_0003.JPG: the original could not be downloaded from iCloud" in result.output
    [chunk] = list((tmp_path / "stage").iterdir())
    assert not (chunk / "2019/2019-07-14/IMG_0002.JPG").exists()
    assert (chunk / "2019/2019-07-14/IMG_0001.HEIC").is_file()
    assert "Removed 2 exported files" in result.output
    assert "2019/2019-07-14/IMG_0001.HEIC: not verified in the archive" in result.output


def test_declined_upload_adds_nothing(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    library = use(monkeypatch, library_sample())
    result = run("import", answer="n\n")
    assert result.exit_code == 1
    assert library.added == {}
    assert "not verified in the archive" in result.output
    [chunk] = list(staging().iterdir())
    assert (chunk / "2019/2019-07-14/IMG_0001.mov").is_file()
    assert f"Kept in {chunk} (7 files)" in result.output
    assert "Removed" not in result.output


def test_nothing_exported(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    ready(monkeypatch, session)
    use(monkeypatch, library_sample(broken={"live", "plain", "cloud"}))
    result = run("import", "--yes")
    assert result.exit_code == 1
    assert "no item could be exported, so nothing was archived" in result.output


def test_chunk_size_leaves_the_rest_for_the_next_run(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    library = use(
        monkeypatch,
        FakeLibrary(
            [
                item("a", "A.JPG", "2019-01-01T08:00:00", size=3 * GB),
                item("b", "B.JPG", "2019-01-02T08:00:00", size=3 * GB),
            ]
        ),
    )
    result = run("import", "--yes", "--chunk-gb", "4")
    assert result.exit_code == 0, result.output
    assert library.exported == ["a"]
    assert "1 item will wait for the next run." in result.output
    assert "Run the same command again" in result.output


def test_album_error(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    ready(monkeypatch, session)
    use(monkeypatch, library_sample(album_error="Photos said no"))
    result = run("import", "--yes")
    assert result.exit_code == 1
    assert "Photos said no" in result.output
    assert "run the same command again to add them to the album" in result.output


def test_report_failure_adds_nothing(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    library = use(monkeypatch, library_sample())

    def broken(*_: object, **__: object) -> None:
        raise catalog.CatalogError("catalog locked")

    monkeypatch.setattr(photos.catalog, "open_read_only", broken)
    monkeypatch.setattr(cli, "run_archive", lambda *_a, **_k: 0)
    result = run("import", "--yes")
    assert result.exit_code == 1
    assert "could not check which items are archived: catalog locked" in result.output
    assert library.added == {}


def test_keep_staging_removes_nothing(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    library = use(monkeypatch, library_sample())
    result = run("import", "--yes", "--keep-staging")
    assert result.exit_code == 0, result.output
    assert library.added == {ARCHIVED_ALBUM: ["live", "plain", "cloud"]}
    [chunk] = list(staging().iterdir())
    assert len([path for path in chunk.rglob("*") if path.is_file()]) == 7
    assert f"The staging folder {chunk} only holds copies" in result.output
    assert "IceDepot did not delete anything" in result.output


def test_cleanup_touches_only_this_run(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    use(monkeypatch, library_sample())
    older = staging() / "chunk-20200101-000000"
    older.mkdir(parents=True)
    (older / "IMG_0009.JPG").write_bytes(b"kept")
    mine = staging() / "mine.txt"
    mine.write_bytes(b"kept")
    result = run("import", "--yes")
    assert result.exit_code == 0, result.output
    assert (older / "IMG_0009.JPG").read_bytes() == b"kept"
    assert mine.read_bytes() == b"kept"
    assert sorted(path.name for path in staging().iterdir()) == [
        "chunk-20200101-000000",
        "mine.txt",
    ]


def test_cleanup_refused(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    ready(monkeypatch, session)
    use(monkeypatch, library_sample())

    def refuse(*_: object) -> None:
        raise photos_import.PhotosError("refused for the test")

    monkeypatch.setattr(photos_import, "remove_staged_copies", refuse)
    result = run("import", "--yes")
    assert "refused for the test" in result.output
    assert "IceDepot did not delete anything" in result.output
    [chunk] = list(staging().iterdir())
    assert (chunk / "2019/2019-07-14/IMG_0001.mov").is_file()


def test_folder_left_with_other_files(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    use(monkeypatch, library_sample())
    real = photos_import.remove_staged_copies

    def with_extra(folder: Path, decision: photos_import.AlbumDecision) -> photos_import.Cleanup:
        (folder / "notes.txt").write_bytes(b"not exported")
        return real(folder, decision)

    monkeypatch.setattr(photos_import, "remove_staged_copies", with_extra)
    result = run("import", "--yes")
    assert result.exit_code == 0, result.output
    assert "still holds files IceDepot did not export" in result.output


def test_bursts_left_out_and_raw_pairs_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    library = use(
        monkeypatch,
        FakeLibrary(
            [
                item("pair", "IMG_0005.JPG", "2019-07-14T10:00:00", has_raw=True),
                item("burst", "IMG_0006.JPG", "2019-07-14T11:00:00", burst=True),
                item("plain", "IMG_0007.JPG", "2019-07-14T12:00:00"),
            ]
        ),
    )
    result = run("import", "--dry-run")
    assert result.exit_code == 0, result.output
    assert "Left out: 1 burst." in result.output
    assert "Selected: 2 items" in result.output
    assert "1 RAW+JPEG pair (both files kept together)" in result.output
    assert library.exported == []


def test_items_photos_does_not_take_are_listed(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    library = use(monkeypatch, library_sample(refused={"plain"}))
    result = run("import", "--yes")
    assert result.exit_code == 1, result.output
    assert f'Added 2 items to the Photos album "{ARCHIVED_ALBUM}".' in result.output
    assert "Photos did not add 1 item to the album" in result.output
    assert "IMG_0002.JPG" in result.output
    assert sorted(library.added[ARCHIVED_ALBUM]) == ["cloud", "live"]


def test_failed_items_are_tried_after_the_others(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    items = [
        item("a", "A.JPG", "2019-01-01T08:00:00", size=3 * GB),
        item("b", "B.JPG", "2019-01-02T08:00:00", size=3 * GB),
    ]
    library = use(monkeypatch, FakeLibrary(items, broken={"a"}))
    assert run("import", "--yes", "--chunk-gb", "4").exit_code == 1
    assert library.exported == []
    result = run("import", "--yes", "--chunk-gb", "4")
    assert result.exit_code == 0, result.output
    assert library.exported == ["b"]
    library.broken = set()
    assert run("import", "--yes", "--chunk-gb", "4").exit_code == 0
    assert library.added == {ARCHIVED_ALBUM: ["b", "a"]}
    assert photos_import.read_failures(config.data_dir()) == {}


def test_failures_that_cannot_be_saved(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    use(monkeypatch, library_sample(refused={"plain"}))

    def refuse(*_args: object) -> None:
        raise PermissionError("Permission denied")

    monkeypatch.setattr(photos_import, "save_failures", refuse)
    result = run("import", "--yes")
    assert "could not save which items failed (Permission denied)" in result.output


def test_edits_are_named_and_kept(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    ready(monkeypatch, session)
    library = use(monkeypatch, FakeLibrary([item("e", "IMG_0001.JPG", edited=True)]))
    assert "Edited in Photos: 1 item." in run("import", "--dry-run").output
    assert "Edited in Photos" not in run("import", "--dry-run", "--edited").output
    result = run("import", "--yes", "--keep-staging")
    assert result.exit_code == 0, result.output
    assert library.added == {ARCHIVED_ALBUM: ["e"]}
    with catalog.open_read_only() as archived:
        keys = {row.key for row in archived.all_objects()}
    assert "data/apple-photos/2019/2019-07-14/IMG_0001.AAE" in keys


def test_the_rules_for_folders_do_not_count(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    """No sidecar and no video of a Live Photo is left behind."""
    ready(monkeypatch, session)
    library = use(monkeypatch, library_sample())
    config.save(config.Settings(leave_out=rules.checked(["*.xmp"], ["video"], "10 KB")))
    result = run("import", "--yes")
    assert result.exit_code == 0, result.output
    assert library.added == {ARCHIVED_ALBUM: ["live", "plain", "cloud"]}
    assert "Left out by your rules" not in result.output
