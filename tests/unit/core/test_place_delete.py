# SPDX-License-Identifier: Apache-2.0
"""Delete folders, and files from one folder only: specs/archive-delete. moto and temporary
folders only, no real AWS."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from moto import mock_aws

from icedepot.core import (
    archive,
    archive_delete,
    browse,
    bucket_files,
    catalog,
    deletions,
    marker,
    media,
    moves,
    place_delete,
    places,
    plan,
    rebuild,
    report,
    scanner,
    storage,
    sync,
)
from icedepot.core.catalog import STATUS_MISSING, STATUS_UPLOADING, STATUS_VERIFIED
from tests.media_fixtures import photo
from tests.s3_checksums import BUCKET, REGION, emulate_checksums, make_bucket


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        emulate_checksums(client)
        yield client


@pytest.fixture
def cat() -> Iterator[catalog.Catalog]:
    """This computer's own catalog: what ``run`` opens by itself."""
    with catalog.open_catalog() as opened:
        yield opened


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return root


def send(folder: Path, s3: Any, cat: catalog.Catalog, collection: str) -> None:
    hashes = scanner.hash_files(scanner.scan(folder))
    archive_plan = plan.build_plan(hashes, collection, cat, bucket=BUCKET)
    assert archive.carry_out(
        archive_plan, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE
    ).ok


@pytest.fixture
def archived(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> catalog.Catalog:
    """``family`` first, then ``phone``. Two files of ``phone`` were in ``family`` already, and
    ``phone/only.txt`` was found twice in ``phone``."""
    family = {"a.txt": "a", "2019/b.txt": "b", "f.txt": "f"}
    phone = {"copy a.txt": "a", "in/b.txt": "b", "only.txt": "o", "in/only.txt": "o", "z.txt": "z"}
    send(write(tmp_path / "family", family), s3, cat, "family")
    send(write(tmp_path / "phone", phone), s3, cat, "phone")
    return cat


def shown(cat: catalog.Catalog) -> dict[str, str]:
    """Where each verified file is shown, by its key without ``data/``."""
    return {
        str(key).removeprefix("data/"): places.join(collection, path)
        for key, collection, path in cat.query(
            "SELECT key, place_collection, place_path FROM objects WHERE status = 'verified' "
            "ORDER BY key"
        )
    }


def paths(cat: catalog.Catalog) -> list[str]:
    rows = cat.query("SELECT collection || '/' || rel_path FROM aliases ORDER BY 1")
    return [str(row[0]) for row in rows]


def stored(s3: Any, prefix: str = "data/") -> list[str]:
    answer = s3.list_object_versions(Bucket=BUCKET, Prefix=prefix)
    found = answer.get("Versions", []) + answer.get("DeleteMarkers", [])
    return sorted({str(one["Key"]).removeprefix("data/") for one in found})


def of(cat: catalog.Catalog, *folders: str, keys: tuple[str, ...] = ()) -> place_delete.PlacePlan:
    return place_delete.plan(cat, BUCKET, folders=[moves.parse(one) for one in folders], keys=keys)


def run(s3: Any, wanted: place_delete.PlacePlan, **options: Any) -> place_delete.Outcome:
    options = {"admin_s3": s3, "confirmed": True, **options}
    return place_delete.run(wanted, s3=s3, **options)


def move(s3: Any, cat: catalog.Catalog, target: str, **what: Any) -> None:
    moves.run(moves.plan(cat, BUCKET, moves.parse(target), **what), s3=s3)


# The plan


def test_a_folder_says_what_leaves_and_what_stays(archived: catalog.Catalog, s3: Any) -> None:
    wanted = of(archived, "phone")
    assert [item.key for item in wanted.leaving.items] == [
        "data/phone/in/only.txt",
        "data/phone/z.txt",
    ] or [item.key for item in wanted.leaving.items] == ["data/phone/only.txt", "data/phone/z.txt"]
    assert wanted.leaving.charge is not None and wanted.leaving.charge > 0
    # Files of ``family`` that were found in ``phone`` too: only that path goes.
    assert [(line.path, line.stays_at) for line in place_delete.staying_lines(wanted)] == [
        ("phone/in/b.txt", "family/2019/b.txt"),
        ("phone/copy a.txt", "family/a.txt"),
    ]
    assert wanted.count == 4
    assert stored(s3, "_deletions/") == []


def test_the_file_shows_at_its_other_place(archived: catalog.Catalog) -> None:
    wanted = of(archived, "family")
    assert [item.key for item in wanted.leaving.items] == ["data/family/f.txt"]
    assert [(line.path, line.stays_at) for line in place_delete.staying_lines(wanted)] == [
        ("family/2019/b.txt", "phone/in/b.txt"),
        ("family/a.txt", "phone/copy a.txt"),
    ]


def test_only_the_folder_and_what_is_below_it(
    s3: Any, cat: catalog.Catalog, tmp_path: Path
) -> None:
    files = {"Samui/a.txt": "1", "Samui/beach/b.txt": "2", "Samui 2020/c.txt": "3"}
    send(write(tmp_path / "trips", files), s3, cat, "trips")
    # On its own, because a disk of Windows or macOS takes samui and Samui for one folder.
    send(write(tmp_path / "lower", {"samui/d": "4"}), s3, cat, "trips")
    assert [item.path for item in of(cat, "trips/Samui").leaving.items] == [
        "trips/Samui/a.txt",
        "trips/Samui/beach/b.txt",
    ]
    assert len(of(cat, "trips").leaving.items) == 4


@pytest.mark.parametrize("folder", ["", "nowhere", "phone/in/b.txt", "family/20"])
def test_nothing_there(archived: catalog.Catalog, folder: str) -> None:
    with pytest.raises(place_delete.NotFound):
        of(archived, folder)


def test_unknown_file(archived: catalog.Catalog) -> None:
    with pytest.raises(place_delete.NotFound):
        of(archived, keys=("data/phone/none.txt",))


def test_files_being_uploaded_stay(archived: catalog.Catalog) -> None:
    archived._db.execute(
        "UPDATE objects SET status = ? WHERE key = 'data/phone/z.txt'", (STATUS_UPLOADING,)
    )
    wanted = of(archived, "phone")
    assert wanted.uploading == 1
    assert "data/phone/z.txt" not in [item.key for item in wanted.leaving.items]
    archived._db.execute("UPDATE objects SET status = ?", (STATUS_UPLOADING,))
    with pytest.raises(place_delete.NotFound, match="still being uploaded"):
        of(archived, "phone")


def test_a_file_whose_other_path_cannot_be_shown_stays(archived: catalog.Catalog) -> None:
    archived._db.execute("DELETE FROM aliases")
    f = archived.object_by_key("data/family/f.txt", BUCKET)
    assert f is not None
    archived.add_alias(f.id, "old", "x" * places.MAX_PLACE_BYTES)
    wanted = of(archived, "family")
    assert wanted.not_shown == 1
    assert "data/family/f.txt" not in [item.key for item in wanted.leaving.items]


def test_a_file_moved_in_is_named_first_with_its_key(archived: catalog.Catalog, s3: Any) -> None:
    move(s3, archived, "phone", keys=["data/family/f.txt"])
    lines = place_delete.leaving_lines(of(archived, "phone"))
    assert (lines[0].path, lines[0].key) == ("phone/f.txt", "data/family/f.txt")
    assert [line.key for line in lines[1:]] == ["", ""]


# Deleting


def test_the_copy_goes_with_its_last_place(archived: catalog.Catalog, s3: Any) -> None:
    outcome = run(s3, of(archived, "family"))
    assert outcome.complete and (outcome.deleted, outcome.stayed) == (1, 2)
    assert "family/f.txt" not in stored(s3)
    assert {"family/a.txt", "family/2019/b.txt"} <= set(stored(s3))
    places_now = shown(archived)
    assert places_now["family/a.txt"] == "phone/copy a.txt"
    assert places_now["family/2019/b.txt"] == "phone/in/b.txt"
    assert [one.name for one in browse.collections(archived, BUCKET)] == ["phone"]
    # The path it was archived from is no place any more: now the copies go too.
    outcome = run(s3, of(archived, "phone"))
    assert (outcome.deleted, outcome.stayed) == (4, 0)
    assert stored(s3) == [] and shown(archived) == {}
    assert outcome.saved is not None and outcome.warnings == []


def test_only_the_other_path_goes(archived: catalog.Catalog, s3: Any) -> None:
    outcome = run(s3, of(archived, "phone"))
    assert (outcome.deleted, outcome.stayed) == (2, 2)
    assert shown(archived) == {
        "family/2019/b.txt": "family/2019/b.txt",
        "family/a.txt": "family/a.txt",
        "family/f.txt": "family/f.txt",
    }
    assert paths(archived) == []


def test_a_file_moved_out_stays(archived: catalog.Catalog, s3: Any) -> None:
    move(s3, archived, "family/kept", keys=["data/phone/z.txt"])
    run(s3, of(archived, "phone"))
    assert shown(archived)["phone/z.txt"] == "family/kept/z.txt"
    assert "phone/z.txt" in stored(s3)


def test_a_whole_moved_folder_goes_from_where_it_is_shown(
    archived: catalog.Catalog, s3: Any
) -> None:
    move(s3, archived, "old", folders=[("family", "")])
    outcome = run(s3, of(archived, "old/family"))
    assert (outcome.deleted, outcome.stayed) == (1, 2)
    assert shown(archived)["family/a.txt"] == "phone/copy a.txt"


def test_a_chosen_file_goes_from_its_folder_only(archived: catalog.Catalog, s3: Any) -> None:
    wanted = of(archived, keys=("data/family/a.txt", "data/family/f.txt"))
    assert [item.key for item in wanted.leaving.items] == ["data/family/f.txt"]
    outcome = run(s3, wanted)
    assert (outcome.deleted, outcome.stayed) == (1, 1)
    assert shown(archived)["family/a.txt"] == "phone/copy a.txt"
    # Again, at the place it is shown now: this was the last one.
    wanted = of(archived, keys=("data/family/a.txt",))
    assert [item.shown_at for item in wanted.leaving.items] == ["phone/copy a.txt"]
    run(s3, wanted)
    assert "family/a.txt" not in stored(s3)


def test_no_admin_role_when_every_file_stays(archived: catalog.Catalog, s3: Any) -> None:
    wanted = of(archived, "family/2019")
    assert wanted.leaving.items == ()
    before = stored(s3)
    outcome = run(s3, wanted, admin_s3=None)
    assert outcome.result is None and outcome.stayed == 1
    assert stored(s3) == before
    with pytest.raises(archive_delete.DeleteError, match="IceDepotAdmin"):
        run(s3, of(archived, "phone"), admin_s3=None)


def test_nothing_without_a_confirmation(archived: catalog.Catalog, s3: Any) -> None:
    before = stored(s3, "")
    with pytest.raises(place_delete.NotConfirmed):
        run(s3, of(archived, "phone"), confirmed=False)
    assert stored(s3, "") == before


def test_the_local_file_of_a_place_taken_away(
    archived: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    """The file is still in the archive, so its local copy is still safe to delete."""
    run(s3, of(archived, "family"))
    found = report.build(scanner.scan(tmp_path / "family"), "family", archived, BUCKET)
    assert sorted(one.rel_path for one in found.safe) == ["2019/b.txt", "a.txt"]


def live_photo(s3: Any, cat: catalog.Catalog, folder: str) -> tuple[str, str]:
    made = []
    for name, kind, seconds in (("I.jpg", media.PHOTO, None), ("I.mov", media.VIDEO, 2.9)):
        body = f"{folder}/{name}".encode()
        sha = hashlib.sha256(body).hexdigest()
        key = f"data/{folder}/{name}"
        s3.put_object(Bucket=BUCKET, Key=key, Body=body, Metadata={storage.META_SHA256: sha})
        found = cat.add_object(
            bucket=BUCKET,
            key=key,
            collection=folder,
            rel_path=name,
            size=len(body),
            sha256=sha,
            mtime_ns=0,
            status=STATUS_VERIFIED,
        )
        cat.set_media(found.id, media.Media(kind=kind, duration_s=seconds))
        made.append(key)
    return made[0], made[1]


def test_a_live_photo_goes_with_its_video(s3: Any, cat: catalog.Catalog) -> None:
    photo_key, video_key = live_photo(s3, cat, "phone")
    wanted = of(cat, keys=(photo_key,))
    assert [item.key for item in wanted.leaving.items] == [photo_key, video_key]
    assert place_delete.leaving_lines(wanted)[1].notes == (
        "the video of the Live Photo phone/I.jpg",
    )


def test_a_video_shown_in_another_folder_stays(s3: Any, cat: catalog.Catalog) -> None:
    photo_key, video_key = live_photo(s3, cat, "phone")
    cat.set_places(BUCKET, [(video_key, "videos", "I.mov")])
    wanted = of(cat, keys=(photo_key,))
    assert [item.key for item in wanted.leaving.items] == [photo_key]
    assert "stays in the archive" in place_delete.leaving_lines(wanted)[0].notes[0]


def test_thumbnails_go_with_the_files(s3: Any, cat: catalog.Catalog, tmp_path: Path) -> None:
    for number in range(3):
        photo(tmp_path / "p" / f"{number}.jpg", (100 + number, 60))
    send(tmp_path / "p", s3, cat, "p")
    assert len(stored(s3, "_thumbs/")) == 6
    outcome = run(s3, of(cat, "p"))
    assert outcome.result is not None and outcome.result.thumbs_removed == 6
    assert stored(s3, "_thumbs/") == []


# Holding through a sync, a merge and a rebuild


@pytest.mark.parametrize("folder", ["family", "phone", "family/2019", "phone/in"])
def test_a_rebuilt_catalog_is_the_same(archived: catalog.Catalog, s3: Any, folder: str) -> None:
    run(s3, of(archived, folder))
    for snapshots in (True, False):
        result = rebuild.rebuild(s3, BUCKET, use_snapshots=snapshots)
        with result.catalog as rebuilt:
            assert shown(rebuilt) == shown(archived)
            assert paths(rebuilt) == paths(archived)
        assert result.missing == [] and result.problems == []


def test_two_computers_that_both_changed(
    archived: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    two = tmp_path / "two"
    sync.sync(s3, BUCKET)
    sync.sync(s3, BUCKET, folder=two, device="two")
    run(s3, of(archived, "family"))
    with catalog.open_catalog(two) as other:
        send(write(tmp_path / "work", {"w.txt": "w"}), s3, other, "work")
    assert sync.sync(s3, BUCKET, folder=two, device="two").action is sync.Action.MERGED
    sync.sync(s3, BUCKET)
    expected = {
        "family/2019/b.txt": "phone/in/b.txt",
        "family/a.txt": "phone/copy a.txt",
        "work/w.txt": "work/w.txt",
    }
    with catalog.open_read_only(two) as other:
        assert expected.items() <= shown(other).items()
        assert "family/f.txt" not in shown(other)
        assert shown(other) == shown(archived)


def test_an_older_move_followed_again_does_not_bring_the_place_back(
    archived: catalog.Catalog, s3: Any
) -> None:
    move(s3, archived, "sorted", folders=[("family", "")])
    run(s3, of(archived, "sorted"))
    before = shown(archived)
    archived._db.execute("DELETE FROM moves")  # as when an older IceDepot saved the catalog
    moves.catch_up(s3, BUCKET, archived)
    assert shown(archived) == before


# Only what was shown


def test_a_plan_that_changed_deletes_nothing(archived: catalog.Catalog, s3: Any) -> None:
    wanted = of(archived, "phone")
    before = stored(s3, "")
    z = archived.object_by_key("data/phone/z.txt", BUCKET)
    assert z is not None
    archived.add_alias(z.id, "work", "z.txt")  # it has another place now
    with pytest.raises(place_delete.Changed):
        run(s3, wanted)
    assert [key for key in stored(s3, "") if key != bucket_files.MARKER_KEY] == before
    assert marker.load(s3, BUCKET).marker.lock is None
    archived._db.execute("DELETE FROM aliases")
    archived._db.execute("DELETE FROM objects WHERE place_collection = 'phone'")
    with pytest.raises(place_delete.Changed):
        run(s3, wanted)


def test_a_catalog_saved_by_another_computer_deletes_nothing(
    archived: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    two = tmp_path / "two"
    sync.sync(s3, BUCKET)
    sync.sync(s3, BUCKET, folder=two, device="two")
    wanted = of(archived, "phone")
    with catalog.open_catalog(two) as other:
        send(write(tmp_path / "work", {"z.txt": "z"}), s3, other, "work")
    sync.sync(s3, BUCKET, folder=two, device="two")
    with pytest.raises(place_delete.Changed):
        run(s3, wanted)
    sync.sync(s3, BUCKET)
    wanted = of(archived, "phone")
    assert "phone/z.txt" in [line.path for line in place_delete.staying_lines(wanted)]
    run(s3, wanted)
    assert shown(archived)["phone/z.txt"] == "work/z.txt"


def test_a_file_moved_out_on_another_computer_is_not_deleted(
    archived: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    two = tmp_path / "two"
    sync.sync(s3, BUCKET)
    sync.sync(s3, BUCKET, folder=two, device="two")
    wanted = of(archived, "phone")
    with catalog.open_catalog(two) as other:
        moved = moves.plan(other, BUCKET, ("family", ""), keys=["data/phone/z.txt"])
    moves.run(moved, s3=s3, open_catalog=lambda: catalog.open_catalog(two))
    with pytest.raises(place_delete.Changed):
        run(s3, wanted)
    assert "phone/z.txt" in stored(s3)


class Failing:
    """An everyday client whose reads under a prefix fail."""

    def __init__(self, s3: Any, prefix: str) -> None:
        self.s3, self.prefix = s3, prefix

    def __getattr__(self, name: str) -> Any:
        return getattr(self.s3, name)

    def get_object(self, **kwargs: Any) -> Any:
        if str(kwargs["Key"]).startswith(self.prefix):
            raise ClientError({"Error": {"Code": "SlowDown"}}, "GetObject")
        return self.s3.get_object(**kwargs)


@pytest.fixture
def two(archived: catalog.Catalog, s3: Any, tmp_path: Path) -> Path:
    """A second computer, synced with this one."""
    folder = tmp_path / "two"
    sync.sync(s3, BUCKET)
    sync.sync(s3, BUCKET, folder=folder, device="two")
    return folder


def move_out(s3: Any, folder: Path, key: str = "data/phone/z.txt") -> None:
    """Move a file to ``family`` on the computer whose catalog is in ``folder``."""
    with catalog.open_catalog(folder) as other:
        moved = moves.plan(other, BUCKET, ("family", ""), keys=[key])
    moves.run(moved, s3=s3, open_catalog=lambda: catalog.open_catalog(folder))


def test_a_move_that_cannot_be_read_deletes_nothing(
    archived: catalog.Catalog, s3: Any, two: Path
) -> None:
    move_out(s3, two)
    with pytest.raises(archive_delete.NotCertain, match="SlowDown"):
        run(Failing(s3, "_moves/"), of(archived, "phone"))
    assert "phone/z.txt" in stored(s3)


def test_a_move_by_a_newer_version_deletes_nothing(
    archived: catalog.Catalog, s3: Any, two: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(moves, "VERSION", 3)
        move_out(s3, two)
    with pytest.raises(archive_delete.NewerRecords, match="update this one"):
        run(s3, of(archived, "phone"))
    assert "phone/z.txt" in stored(s3)


def test_a_run_that_did_not_save_its_catalog_counts(
    archived: catalog.Catalog, s3: Any, two: Path, tmp_path: Path
) -> None:
    """The other computer went down after its archive run wrote its manifest."""
    with catalog.open_catalog(two) as other:
        send(write(tmp_path / "work", {"z.txt": "z"}), s3, other, "work")
    wanted = of(archived, "phone")
    with pytest.raises(archive_delete.NotCertain):
        run(Failing(s3, "_manifests/"), wanted)
    with pytest.raises(place_delete.Changed):
        run(s3, wanted)
    again = of(archived, "phone")
    assert "phone/z.txt" in [line.path for line in place_delete.staying_lines(again)]
    run(s3, again)
    assert shown(archived)["phone/z.txt"] == "work/z.txt"


class PowerCut:
    """S3, for a computer that goes down when it is about to write a manifest."""

    def __init__(self, s3: Any) -> None:
        self.s3 = s3

    def __getattr__(self, name: str) -> Any:
        return getattr(self.s3, name)

    def put_object(self, **kwargs: Any) -> Any:
        if str(kwargs["Key"]).startswith("_manifests/"):
            raise KeyboardInterrupt
        return self.s3.put_object(**kwargs)


@pytest.mark.parametrize("finished_by", ["archive", "sync"])
def test_a_run_cut_off_whose_file_was_seen_first_counts(
    archived: catalog.Catalog, s3: Any, two: Path, tmp_path: Path, finished_by: str
) -> None:
    """The other computer went down before its manifest. This one takes in the file it uploaded,
    from the file's own details. Then the manifest comes, with a place of another file."""
    with catalog.open_catalog(two) as other:
        send(write(tmp_path / "alpha", {"a.txt": "a"}), s3, other, "alpha")
    sync.sync(s3, BUCKET, folder=two, device="two")
    with catalog.open_catalog(two) as other, pytest.raises(KeyboardInterrupt):
        send(write(tmp_path / "work", {"n.txt": "new", "z.txt": "z"}), PowerCut(s3), other, "work")
    send(write(tmp_path / "more", {"m.txt": "m"}), s3, archived, "more")
    assert sync.sync(s3, BUCKET).action is sync.Action.MERGED
    assert shown(archived)["work/n.txt"] == "work/n.txt"
    assert len(archived.batches_without_manifest(BUCKET)) == 1
    if finished_by == "archive":
        with catalog.open_catalog(two) as other:
            assert archive.finish_unfinished(s3, BUCKET, other).manifests
    else:
        sync.sync(s3, BUCKET, folder=two, device="two")
        sync.sync(s3, BUCKET)
    wanted = of(archived, "phone")
    if finished_by == "archive":
        with pytest.raises(place_delete.Changed):
            run(s3, wanted)
        wanted = of(archived, "phone")
    assert "phone/z.txt" in [line.path for line in place_delete.staying_lines(wanted)]
    run(s3, wanted)
    assert "phone/z.txt" in stored(s3)
    assert not archived.batches_without_manifest(BUCKET)


def test_a_manifest_that_can_never_be_read_does_not_stop_a_delete(
    archived: catalog.Catalog, s3: Any
) -> None:
    key = "_manifests/20260101T000000Z-abcdef.jsonl.gz"
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"no manifest")
    assert run(s3, of(archived, "phone")).complete


@pytest.mark.parametrize("change", ["place", "run", "saved"])
def test_one_file_with_a_new_place_is_not_deleted(
    archived: catalog.Catalog, s3: Any, two: Path, tmp_path: Path, change: str
) -> None:
    """The delete of a file by its key goes by what the person saw too."""
    deletion = archive_delete.plan(archived, BUCKET, ["data/phone/z.txt"])
    if change == "place":
        move_out(s3, two)
    else:
        with catalog.open_catalog(two) as other:
            send(write(tmp_path / "work", {"z.txt": "z"}), s3, other, "work")
        if change == "saved":
            sync.sync(s3, BUCKET, folder=two, device="two")
    with pytest.raises(archive_delete.Changed):
        archive_delete.run(deletion, s3=s3, admin_s3=s3, confirmed=True)
    assert "phone/z.txt" in stored(s3)


def test_a_file_moved_out_while_the_delete_runs_stays(
    many: catalog.Catalog, s3: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_delete, "GROUP", 4)
    folder = tmp_path / "two"
    sync.sync(s3, BUCKET)
    sync.sync(s3, BUCKET, folder=folder, device="two")

    def progress(deletes: bool, done: int, _total: int) -> None:
        if deletes and done == 1:
            for name in ("09", "10", "11"):
                move_out(s3, folder, f"data/many/{name}.txt")

    outcome = run(s3, of(many, "many"), progress=progress)
    assert outcome.complete and (outcome.deleted, outcome.moved) == (9, 3)
    assert shown(many)["many/10.txt"] == "family/10.txt"
    assert deletions.read(s3, BUCKET).keys.keys() == {f"data/many/{n:02d}.txt" for n in range(9)}


def test_moves_not_readable_while_the_delete_runs_stop_it(
    many: catalog.Catalog, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_delete, "GROUP", 4)
    real, calls = moves.catch_up, []

    def fails_later(*args: Any) -> moves.Followed:
        calls.append(1)
        return real(*args) if len(calls) < 3 else moves.Followed(problems=["x"], incomplete=True)

    monkeypatch.setattr(moves, "catch_up", fails_later)
    outcome = run(s3, of(many, "many"))
    assert outcome.deleted == 1 and not outcome.complete
    assert len(shown(many)) == 11


# Archived again after a delete


def test_a_place_archived_again_keeps_the_file(
    archived: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    run(s3, of(archived, "family"))
    assert shown(archived)["family/a.txt"] == "phone/copy a.txt"
    send(tmp_path / "family", s3, archived, "family")
    run(s3, of(archived, "phone"))
    assert shown(archived)["family/a.txt"] == "family/a.txt"
    with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as again:
        assert shown(again) == shown(archived)


def test_archived_again_after_a_plain_move_stays_where_it_was_moved(
    archived: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    move(s3, archived, "sorted", keys=["data/phone/z.txt"])
    before = paths(archived)
    send(tmp_path / "phone", s3, archived, "phone")
    assert paths(archived) == before


def test_the_name_of_another_file_gets_a_number(s3: Any, cat: catalog.Catalog) -> None:
    root = Path(str(catalog.catalog_path())).parent / "source"
    send(write(root / "1" / "family", {"x.txt": "first"}), s3, cat, "family")
    send(write(root / "1" / "phone", {"x.txt": "first"}), s3, cat, "phone")
    send(write(root / "2" / "phone", {"x.txt": "edited"}), s3, cat, "phone")
    wanted = of(cat, "family")
    assert [one.stays_at for one in place_delete.staying_lines(wanted)] == ["phone/x (2).txt"]
    run(s3, wanted)
    assert shown(cat) == {"family/x.txt": "phone/x (2).txt", "phone/x.txt": "phone/x.txt"}


def test_two_copies_in_one_folder_go_together(
    cat: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    send(write(tmp_path / "phone", {"a.txt": "a", "a copy.txt": "a"}), s3, cat, "phone")
    (key,) = (f"data/{key}" for key in shown(cat))
    wanted = of(cat, keys=(key,))
    assert not wanted.staying
    assert "also recorded as phone/" in str(place_delete.leaving_lines(wanted)[0].notes)
    run(s3, wanted)
    assert stored(s3) == []


def test_a_folder_the_user_made_goes_too(
    archived: catalog.Catalog, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    for inside, name in ((moves.TOP, "trip"), (("trip", ""), "empty"), (moves.TOP, "other")):
        moves.run(moves.plan_new(archived, BUCKET, inside, name), s3=s3)
    move(s3, archived, "trip", keys=["data/phone/z.txt"])

    def refuse(*_: Any, **__: Any) -> None:
        raise moves.MoveError(moves.Why.NOT_RECORDED, "SlowDown")

    with monkeypatch.context() as patch:
        patch.setattr(moves, "forget_folders", refuse)
        outcome = run(s3, of(archived, "trip"))
    assert outcome.deleted == 1 and "can still show in trip:" in str(outcome.warnings)
    assert archived.folders(BUCKET) == [("other", ""), ("trip", ""), ("trip", "empty")]
    move(s3, archived, "trip", keys=["data/family/f.txt"])
    assert run(s3, of(archived, "trip")).warnings == []
    assert archived.folders(BUCKET) == [("other", "")]
    with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as again:
        assert again.folders(BUCKET) == [("other", "")]


def test_all_folders_the_user_made_go_with_one_record(archived: catalog.Catalog, s3: Any) -> None:
    for name in ("one", "two/deep", "three"):
        moves.run(moves.plan_new(archived, BUCKET, moves.TOP, name), s3=s3)
    before = len(moves.read(s3, BUCKET).names)
    outcome = run(s3, of(archived, "one", "two", "phone"))
    assert outcome.warnings == [] and archived.folders(BUCKET) == [("three", "")]
    assert len(moves.read(s3, BUCKET).names) == before + 1


def test_the_lost_answer_to_a_record(archived: catalog.Catalog, s3: Any) -> None:
    """S3 has the record, and refuses it when botocore sends it again."""

    class Twice:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def put_object(self, **kwargs: Any) -> Any:
            answer = s3.put_object(**kwargs)
            if str(kwargs["Key"]).startswith("_deletions/"):
                raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
            return answer

    assert run(Twice(), of(archived, "phone")).complete


def test_the_lock_held_elsewhere(archived: catalog.Catalog, s3: Any) -> None:
    held = marker.acquire(s3, BUCKET, device="laptop")
    with pytest.raises(marker.LockBusy):
        run(s3, of(archived, "phone"))
    held.release()
    assert "phone/z.txt" in stored(s3)


# A run that stops


class Refusing:
    """An admin client that refuses to delete some keys."""

    def __init__(self, s3: Any, *keys: str) -> None:
        self.s3, self.keys = s3, keys

    def __getattr__(self, name: str) -> Any:
        return getattr(self.s3, name)

    def delete_objects(self, **kwargs: Any) -> Any:
        for one in kwargs["Delete"]["Objects"]:
            if one["Key"] in self.keys:
                return {"Errors": [{"Code": "AccessDenied", "Key": one["Key"]}]}
        return self.s3.delete_objects(**kwargs)


@pytest.fixture
def many(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> catalog.Catalog:
    send(write(tmp_path / "many", {f"{n:02d}.txt": f"n{n}" for n in range(12)}), s3, cat, "many")
    return cat


def test_a_refused_file_stops_after_its_group(
    many: catalog.Catalog, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_delete, "GROUP", 5)
    outcome = run(
        s3, of(many, "many"), admin_s3=Refusing(s3, "data/many/03.txt", "data/many/04.txt")
    )
    result = outcome.result
    assert result is not None and result.failed is not None and not outcome.complete
    assert result.failed.startswith("data/many/03.txt") and "still archived" in result.failed
    assert outcome.deleted == 4  # the first one, then three of the group
    assert result.not_done == [f"data/many/{n:02d}.txt" for n in (4, *range(6, 12))]
    assert result.partly == []
    assert sorted(shown(many)) == [f"many/{n:02d}.txt" for n in (3, 4, *range(6, 12))]
    assert outcome.saved is not None
    # The folder still shows what is left, and deleting it again goes on.
    assert run(s3, of(many, "many")).deleted == 8
    assert stored(s3) == []


def test_refused_at_the_first_file(many: catalog.Catalog, s3: Any) -> None:
    outcome = run(s3, of(many, "many"), admin_s3=Refusing(s3, "data/many/00.txt"))
    assert outcome.deleted == 0
    assert len(stored(s3)) == 12 and len(shown(many)) == 12


def test_stopped_by_the_person(
    many: catalog.Catalog, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_delete, "GROUP", 4)
    seen: list[tuple[bool, int, int]] = []
    outcome = run(
        s3,
        of(many, "many"),
        progress=lambda *found: seen.append(found),
        stopped=lambda: bool(seen) and seen[-1][:2] == (True, 5),
    )
    assert outcome.stopped and not outcome.complete
    assert outcome.deleted == 5 and len(stored(s3)) == 7
    assert seen == [(False, 0, 12), *((True, done, 12) for done in range(6))]


def test_stopped_while_checking_deletes_nothing(many: catalog.Catalog, s3: Any) -> None:
    with pytest.raises(archive_delete.Stopped, match=r"Stopped\. Nothing was deleted\."):
        run(s3, of(many, "many"), stopped=lambda: True)
    assert len(stored(s3)) == 12 and stored(s3, "_deletions/") == []


def test_files_that_stay_keep_their_place_when_the_run_stops(
    archived: catalog.Catalog, s3: Any
) -> None:
    outcome = run(s3, of(archived, "family"), admin_s3=Refusing(s3, "data/family/f.txt"))
    assert not outcome.complete and outcome.stayed == 0
    assert shown(archived)["family/a.txt"] == "family/a.txt"


def set_missing(cat: catalog.Catalog, key: str) -> None:
    one = cat.object_by_key(key, BUCKET)
    assert one is not None
    cat.set_status(one.id, STATUS_MISSING)


def test_a_file_left_missing_goes_the_next_time(many: catalog.Catalog, s3: Any) -> None:
    set_missing(many, "data/many/05.txt")
    s3.delete_object(Bucket=BUCKET, Key="data/many/05.txt")
    wanted = of(many, "many")
    assert "only its records go" in str(place_delete.leaving_lines(wanted)[5].notes)
    run(s3, wanted)
    assert stored(s3) == []
    assert many.all_objects() == []


def test_a_file_called_missing_that_is_there_is_shown_first(many: catalog.Catalog, s3: Any) -> None:
    set_missing(many, "data/many/05.txt")
    with pytest.raises(place_delete.Changed):
        run(s3, of(many, "many"))
    assert len(stored(s3)) == 12 and stored(s3, "_deletions/") == []
    assert len(shown(many)) == 12
    assert run(s3, of(many, "many")).deleted == 12


class Offline:
    """An admin client that loses the network at one of its calls."""

    def __init__(self, s3: Any, call: str, key: str) -> None:
        self.s3, self.call, self.key = s3, call, key

    def __getattr__(self, name: str) -> Any:
        return getattr(self.s3, name)

    def get_paginator(self, name: str) -> Any:
        real = self.s3.get_paginator(name)
        if self.call != "list":
            return real
        outer = self

        class Pages:
            def paginate(self, **kwargs: Any) -> Any:
                if kwargs["Prefix"] == outer.key:
                    raise EndpointConnectionError(endpoint_url="https://s3")
                return real.paginate(**kwargs)

        return Pages()

    def delete_objects(self, **kwargs: Any) -> Any:
        if self.call == "delete" and kwargs["Delete"]["Objects"][0]["Key"] == self.key:
            raise EndpointConnectionError(endpoint_url="https://s3")
        return self.s3.delete_objects(**kwargs)


@pytest.mark.parametrize("call", ["list", "delete"])
def test_the_network_lost_in_a_group(many: catalog.Catalog, s3: Any, call: str) -> None:
    key = "data/many/05.txt"
    outcome = run(s3, of(many, "many"), admin_s3=Offline(s3, call, key))
    assert outcome.result is not None and outcome.result.failed and outcome.deleted == 11
    assert shown(many) == {"many/05.txt": "many/05.txt"}


def test_a_sync_shows_files_again_that_a_delete_left_missing(
    many: catalog.Catalog, s3: Any
) -> None:
    sync.sync(s3, BUCKET)
    for name in ("05", "06"):
        set_missing(many, f"data/many/{name}.txt")
    s3.delete_object(Bucket=BUCKET, Key="data/many/06.txt")
    held = marker.acquire(s3, BUCKET, device="laptop")
    assert sync.sync(s3, BUCKET).action is sync.Action.BUSY  # a delete can be at work
    assert "many/05.txt" not in shown(many)
    held.release()
    sync.sync(s3, BUCKET)
    assert "many/05.txt" in shown(many) and "many/06.txt" not in shown(many)
    assert sync.sync(s3, BUCKET).action is sync.Action.UP_TO_DATE


@pytest.mark.parametrize("prefix", ["_moves/", "_deletions/"])
def test_a_place_that_cannot_be_recorded(archived: catalog.Catalog, s3: Any, prefix: str) -> None:
    class NoRecord:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def put_object(self, **kwargs: Any) -> Any:
            if str(kwargs["Key"]).startswith(prefix):
                raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
            return s3.put_object(**kwargs)

    folder = "family/2019" if prefix == "_moves/" else "phone/in"
    if prefix == "_deletions/":  # so that no file leaves: that record is written first
        o = archived.verified_by_sha256(hashlib.sha256(b"o").hexdigest(), BUCKET)
        assert o is not None
        archived.set_places(BUCKET, [(o.key, "phone", "only.txt")])
        archived._db.execute("DELETE FROM aliases WHERE object_id = ?", (o.id,))
    before, aliases = shown(archived), paths(archived)
    outcome = place_delete.run(of(archived, folder), s3=NoRecord(), confirmed=True)
    assert "AccessDenied" in outcome.not_moved and not outcome.complete
    assert shown(archived) == before and paths(archived) == aliases
    assert marker.load(s3, BUCKET).marker.lock is None


def test_requests_at_the_same_time(many: catalog.Catalog, s3: Any) -> None:
    """After the first file, several originals are removed side by side."""
    names: set[str] = set()

    class Watching:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> Any:
            names.add(threading.current_thread().name)
            return s3.delete_objects(**kwargs)

    assert run(s3, of(many, "many"), admin_s3=Watching()).deleted == 12
    assert len(names) > 1
    assert set(deletions.read(s3, BUCKET).keys) == {f"data/many/{n:02d}.txt" for n in range(12)}


def test_several_folders_and_a_file_together(archived: catalog.Catalog, s3: Any) -> None:
    """The places in all of them count together, and an empty folder goes along."""
    for name in ("empty", "other"):
        moves.run(moves.plan_new(archived, BUCKET, moves.TOP, name), s3=s3)
    alone = {item.key for name in ("phone", "family") for item in of(archived, name).leaving.items}
    both = of(archived, "phone", "family", "empty")
    assert both.empty == (("empty", ""),)
    assert both.staying == () and {item.key for item in both.leaving.items} > alone
    assert run(s3, both).complete
    assert archived.folders(BUCKET) == [("other", "")]
    assert not [one for one in shown(archived).values() if one.startswith(("phone", "family"))]
