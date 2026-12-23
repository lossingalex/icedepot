# SPDX-License-Identifier: Apache-2.0
"""Moving files and folders in the Folders page: specs/move-files. moto and temporary folders."""

from __future__ import annotations

import contextlib
import gzip
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError, ReadTimeoutError
from moto import mock_aws

from icedepot.core import (
    archive,
    archive_delete,
    browse,
    catalog,
    marker,
    media,
    moves,
    places,
    plan,
    rebuild,
    report,
    restore,
    scanner,
    search,
    storage,
    sync,
    totals,
)
from tests.browse_fixtures import add
from tests.s3_checksums import BUCKET, REGION, emulate_checksums, make_bucket

NOW = datetime(2026, 12, 23, 6, 0, 0, tzinfo=UTC)


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        emulate_checksums(client)
        yield client


@pytest.fixture
def cat() -> Iterator[catalog.Catalog]:
    """Two collections: ``trips`` with folders, and ``phone``."""
    with catalog.open_in_memory() as made:
        for path in ("Samui/IMG_1.jpg", "Samui/beach/IMG_2.jpg", "Samui/beach/IMG_3.jpg", "a.txt"):
            add(made, path, collection="trips", bucket=BUCKET)
        for path in ("IMG_1.jpg", "notes.txt"):
            add(made, path, collection="phone", bucket=BUCKET)
        yield made


def shown(cat: catalog.Catalog) -> dict[str, str]:
    """Where each file is shown, by its key without ``data/``."""
    return {
        str(key).removeprefix("data/"): places.join(collection, path)
        for key, collection, path in cat.query(
            "SELECT key, place_collection, place_path FROM objects ORDER BY key"
        )
    }


def changed(cat: catalog.Catalog) -> dict[str, str]:
    return {key: place for key, place in shown(cat).items() if key != place}


def apply(cat: catalog.Catalog, moved: moves.MovePlan) -> None:
    cat.set_places(moved.bucket, [(one.key, *one.target) for one in moved.files])


# Places


@pytest.mark.parametrize(
    ("collection", "path", "usable"),
    [
        ("trips", "Samui/IMG_1.jpg", True),
        ("trips", "x" * 1018, True),
        ("trips", "x" * 1019, False),
        ("trips", "", False),
        ("", "IMG_1.jpg", False),
        ("trips/Samui", "IMG_1.jpg", False),
        ("..", "IMG_1.jpg", False),
        ("trips", "../IMG_1.jpg", False),
        ("trips", "a//IMG_1.jpg", False),
        ("trips", "/IMG_1.jpg", False),
        ("trips", "a\0b", False),
        ("trips", "\ud800.jpg", False),
        (None, "IMG_1.jpg", False),
        ("trips", 7, False),
    ],
)
def test_a_place_never_leads_out_of_its_folder(collection: Any, path: Any, usable: bool) -> None:
    assert places.is_place(collection, path) is usable


# Planning


def test_files_move_to_another_collection(cat: catalog.Catalog) -> None:
    found = moves.plan(
        cat, BUCKET, ("phone", "2019"), keys=["data/trips/a.txt", "data/trips/Samui/IMG_1.jpg"]
    )

    assert {one.key: places.join(*one.target) for one in found.files} == {
        "data/trips/a.txt": "phone/2019/a.txt",
        "data/trips/Samui/IMG_1.jpg": "phone/2019/IMG_1.jpg",
    }
    assert found.size == 2000 and not found.renamed and not found.already


def test_a_folder_moves_with_everything_in_it(cat: catalog.Catalog) -> None:
    apply(cat, moves.plan(cat, BUCKET, ("phone", ""), folders=[("trips", "Samui")]))

    assert changed(cat) == {
        "trips/Samui/IMG_1.jpg": "phone/Samui/IMG_1.jpg",
        "trips/Samui/beach/IMG_2.jpg": "phone/Samui/beach/IMG_2.jpg",
        "trips/Samui/beach/IMG_3.jpg": "phone/Samui/beach/IMG_3.jpg",
    }


def test_a_folder_becomes_a_collection_and_a_collection_a_folder(cat: catalog.Catalog) -> None:
    apply(cat, moves.plan(cat, BUCKET, moves.TOP, folders=[("trips", "Samui/beach")]))
    assert [c.name for c in browse.collections(cat, BUCKET)] == ["beach", "phone", "trips"]

    apply(cat, moves.plan(cat, BUCKET, ("trips", ""), folders=[("phone", "")]))
    assert shown(cat)["phone/IMG_1.jpg"] == "trips/phone/IMG_1.jpg"
    assert [c.name for c in browse.collections(cat, BUCKET)] == ["beach", "trips"]


def test_a_name_that_is_taken_gets_a_number(cat: catalog.Catalog) -> None:
    add(cat, "IMG_1 (2).JPG", collection="phone", bucket=BUCKET)

    found = moves.plan(cat, BUCKET, ("phone", ""), keys=["data/trips/Samui/IMG_1.jpg"])

    assert found.files[0].target == ("phone", "IMG_1 (3).jpg")
    assert found.renamed == list(found.files)


def test_folders_of_the_same_name_are_joined(cat: catalog.Catalog) -> None:
    add(cat, "samui/IMG_1.jpg", collection="phone", bucket=BUCKET)

    found = moves.plan(cat, BUCKET, ("phone", ""), folders=[("trips", "Samui")])

    assert [one.target[1] for one in found.files] == [
        "samui/IMG_1 (2).jpg",
        "samui/beach/IMG_2.jpg",
        "samui/beach/IMG_3.jpg",
    ]


def test_a_live_photo_moves_whole_with_one_number(cat: catalog.Catalog) -> None:
    for name, kind, length in (("IMG_9.HEIC", media.PHOTO, None), ("IMG_9.MOV", media.VIDEO, 3.0)):
        add(cat, name, collection="trips", bucket=BUCKET, kind=kind, duration_s=length)
    add(cat, "IMG_9.MOV", collection="phone", bucket=BUCKET)

    found = moves.plan(cat, BUCKET, ("phone", ""), keys=["data/trips/IMG_9.HEIC"])

    assert sorted(one.target[1] for one in found.files) == ["IMG_9 (2).HEIC", "IMG_9 (2).MOV"]
    apply(cat, found)
    page = browse.folder(cat, BUCKET, "phone")
    assert [i.name for i in page.files.items if i.motion] == ["IMG_9 (2).HEIC"]


def test_two_files_of_one_name_do_not_land_on_each_other(cat: catalog.Catalog) -> None:
    found = moves.plan(
        cat,
        BUCKET,
        ("new", ""),
        keys=["data/trips/Samui/IMG_1.jpg", "data/phone/IMG_1.jpg"],
    )
    assert sorted(one.target[1] for one in found.files) == ["IMG_1 (2).jpg", "IMG_1.jpg"]


def test_what_is_there_already_stays(cat: catalog.Catalog) -> None:
    keys = ["data/trips/Samui/beach/IMG_2.jpg", "data/trips/a.txt"]
    found = moves.plan(cat, BUCKET, ("trips", "Samui/beach"), keys=keys)
    assert [one.key for one in found.files] == ["data/trips/a.txt"] and found.already == 1

    same = moves.plan(cat, BUCKET, ("trips", "Samui"), folders=[("trips", "Samui/beach")])
    assert not same.files and same.already == 2
    top = moves.plan(cat, BUCKET, moves.TOP, folders=[("trips", "")])
    assert not top.files and top.already == 4


@pytest.mark.parametrize(
    ("target", "what", "text"),
    [
        (("trips", "Samui/beach"), {"folders": [("trips", "Samui")]}, "into itself"),
        (("trips", "Samui"), {"folders": [("trips", "Samui")]}, "into itself"),
        (("trips", "Samui"), {"folders": [("trips", "")]}, "into itself"),
        (moves.TOP, {"keys": ["data/trips/a.txt"]}, "outside every"),
        (("phone", ""), {}, "Choose the files"),
        (("phone", ""), {"folders": [moves.TOP]}, "Choose the files"),
        (("phone", ""), {"folders": [("trips", "Nowhere")]}, "No archived file"),
        (("phone", ""), {"keys": ["data/trips/gone.txt"]}, "changed"),
        (("phone", "notes.txt"), {"keys": ["data/trips/a.txt"]}, "already has the name"),
        (("phone", "x" * 1016), {"keys": ["data/trips/a.txt"]}, "too long"),
    ],
)
def test_a_move_that_cannot_be_done_says_why(
    cat: catalog.Catalog, target: moves.Place, what: dict[str, Any], text: str
) -> None:
    with pytest.raises(moves.MoveError, match=text):
        moves.plan(cat, BUCKET, target, **what)


def test_a_folder_can_move_next_to_a_longer_name(cat: catalog.Catalog) -> None:
    add(cat, "Samui 2/x.jpg", collection="trips", bucket=BUCKET)
    found = moves.plan(cat, BUCKET, ("trips", "Samui 2"), folders=[("trips", "Samui")])
    assert found.files[0].target == ("trips", "Samui 2/Samui/IMG_1.jpg")


def test_only_archived_files_of_this_bucket_move(cat: catalog.Catalog) -> None:
    add(cat, "b.txt", collection="trips", bucket="icedepot-123456789012-eu-west-9")
    add(cat, "c.txt", collection="trips", bucket=BUCKET, status=catalog.STATUS_UPLOADING)
    found = moves.plan(cat, BUCKET, ("phone", ""), folders=[("trips", "")])
    assert len(found.files) == 4
    with pytest.raises(moves.MoveError):
        moves.plan(cat, BUCKET, ("phone", ""), keys=["data/trips/c.txt"])


def test_the_target_uses_a_folder_that_is_there(cat: catalog.Catalog) -> None:
    assert moves.folder(cat, BUCKET, moves.parse("TRIPS/samui"), " Beach / 2019 ") == (
        "trips",
        "Samui/beach/2019",
    )
    assert moves.folder(cat, BUCKET, moves.TOP, "Family") == ("Family", "")
    assert moves.folder(cat, BUCKET, moves.parse("/trips//Samui/")) == ("trips", "Samui")
    assert moves.folder(cat, BUCKET, moves.TOP) == moves.TOP


@pytest.mark.parametrize("name", ["..", ".", "a\\b", "a\nb", "a\u200bb", "ok/.."])
def test_a_new_folder_has_a_plain_name(cat: catalog.Catalog, name: str) -> None:
    with pytest.raises(moves.MoveError):
        moves.folder(cat, BUCKET, ("trips", ""), name)


def test_files_go_back_where_they_were_archived(cat: catalog.Catalog) -> None:
    apply(cat, moves.plan(cat, BUCKET, ("phone", "2019"), folders=[("trips", "Samui")]))
    apply(cat, moves.plan(cat, BUCKET, ("trips", ""), keys=["data/trips/Samui/IMG_1.jpg"]))

    one = moves.plan_back(cat, BUCKET, keys=["data/trips/Samui/IMG_1.jpg", "data/trips/a.txt"])
    assert [moved.target for moved in one.files] == [("trips", "Samui/IMG_1.jpg")]
    assert one.already == 1

    apply(cat, moves.plan_back(cat, BUCKET, folders=[("phone", ""), ("trips", "")]))
    assert not changed(cat)
    assert cat.moved_count(BUCKET) == 0


# Where the new place shows, and where it does not


def test_the_new_place_shows_in_folders_search_and_restores(cat: catalog.Catalog) -> None:
    apply(cat, moves.plan(cat, BUCKET, ("Family", "Thailand"), folders=[("trips", "Samui")]))

    view = browse.folder(cat, BUCKET, "Family", "Thailand/Samui")
    assert [item.path for item in view.files.items] == ["Thailand/Samui/IMG_1.jpg"]
    assert [f.path for f in view.folders] == ["Thailand/Samui/beach"]
    names = [branch.name for branch in browse.tree(cat, BUCKET, "Family", "Thailand")]
    assert names == ["Family", "phone", "trips"]
    assert totals.archive_totals(cat, BUCKET).collections == 3
    found = browse.details(cat, BUCKET, view.files.items[0].id)
    assert found.moved_from == "trips/Samui/IMG_1.jpg" and found.folder == "Thailand/Samui"

    def paths(**query: Any) -> list[str]:
        hits = search.search(cat, BUCKET, search.make_query(**query)).items
        return sorted(f"{hit.collection}/{hit.path}" for hit in hits)

    assert paths(words="thailand beach") == [
        "Family/Thailand/Samui/beach/IMG_2.jpg",
        "Family/Thailand/Samui/beach/IMG_3.jpg",
    ]
    assert len(paths(words="trips samui")) == 3  # still found by its first place
    assert len(paths(collection="Family")) == 3 and paths(collection="trips") == ["trips/a.txt"]

    assert len(restore.folder_ids(cat, BUCKET, "Family", "Thailand")) == 3
    with restore.open_store() as store:
        store.add(cat, BUCKET, restore.folder_ids(cat, BUCKET, "Family"))
        basket = store.open_basket(BUCKET)
    assert {(item.collection, item.path) for item in basket.items} == {
        ("Family", "Thailand/Samui/IMG_1.jpg"),
        ("Family", "Thailand/Samui/beach/IMG_2.jpg"),
        ("Family", "Thailand/Samui/beach/IMG_3.jpg"),
    }


def test_the_search_index_follows_every_change(cat: catalog.Catalog) -> None:
    key = "data/trips/a.txt"
    found = cat.object_by_key(key, BUCKET)
    assert found is not None

    def hits(words: str) -> int:
        return search.search(cat, BUCKET, search.make_query(words=words)).total

    apply(cat, moves.plan(cat, BUCKET, ("Papers", ""), keys=[key]))
    assert hits("papers") == 1
    cat.add_alias(found.id, "elsewhere", "a.txt")
    assert hits("papers elsewhere trips") == 1
    apply(cat, moves.plan_back(cat, BUCKET, keys=[key]))
    assert hits("papers") == 0 and hits("elsewhere trips") == 1


def make_folder(root: Path) -> Path:
    for name in ("Samui/a.jpg", "Samui/b.jpg", "c.jpg"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(name.encode())
    return root


def archive_folder(folder: Path, s3: Any, app: Path | None = None) -> archive.ArchiveResult:
    with catalog.open_catalog(app) as cat:
        hashes = scanner.hash_files(scanner.scan(folder))
        made = plan.build_plan(hashes, "trips", cat, bucket=BUCKET)
        return archive.carry_out(
            made, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE
        )


def move(s3: Any, target: moves.Place, app: Path | None = None, **what: Any) -> moves.MovePlan:
    with catalog.open_read_only(app) as cat:
        found = moves.plan(cat, BUCKET, target, **what)
    moves.run(found, s3=s3, open_catalog=lambda: catalog.open_catalog(app), device="Computer")
    return found


def shown_in(app: Path | None = None) -> dict[str, str]:
    with catalog.open_read_only(app) as cat:
        return shown(cat)


def test_a_moved_file_is_still_archived_and_safe_to_delete(s3: Any, tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "trips")
    assert archive_folder(folder, s3).ok
    before = s3.list_objects_v2(Bucket=BUCKET, Prefix="data/")["Contents"]

    move(s3, ("Family", ""), folders=[("trips", "Samui")])

    assert shown_in()["trips/Samui/a.jpg"] == "Family/Samui/a.jpg"
    assert s3.list_objects_v2(Bucket=BUCKET, Prefix="data/")["Contents"] == before
    assert all((folder / name).exists() for name in ("Samui/a.jpg", "Samui/b.jpg", "c.jpg"))
    with catalog.open_read_only() as cat:
        scan = scanner.scan(folder)
        again = plan.build_plan(scanner.hash_files(scan), "trips", cat, bucket=BUCKET)
        assert again.count(plan.Action.UPLOAD) == 0
        assert len(report.build(scan, "trips", cat, BUCKET).safe) == 3
        found = archive_delete.plan(cat, BUCKET, ["data/trips/Samui/a.jpg"]).items[0]
        assert found.path == "trips/Samui/a.jpg"


# The records in the bucket


def records(s3: Any) -> list[str]:
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix=moves.PREFIX).get("Contents", [])
    return [item["Key"] for item in listed]


def test_a_move_writes_its_record_first(s3: Any, tmp_path: Path) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])

    (key,) = records(s3)
    body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
    head, line = (json.loads(text) for text in gzip.decompress(body).splitlines())
    assert head["kind"] == "icedepot-move" and head["version"] == 1 and head["device"] == "Computer"
    assert line == {"key": "data/trips/c.jpg", "collection": "Family", "rel_path": "c.jpg"}


def test_a_refused_record_moves_nothing(s3: Any, tmp_path: Path, monkeypatch: Any) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)

    def refuse(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")

    monkeypatch.setattr(s3, "put_object", refuse)
    with pytest.raises(moves.MoveError, match="AccessDenied"):
        move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    assert shown_in()["trips/c.jpg"] == "trips/c.jpg"


def lost_answer(s3: Any, monkeypatch: Any, code: str | None, stored: bool = True) -> None:
    """S3 stores the record (or not), and the program gets an error all the same."""
    real = s3.put_object

    def put(**wanted: Any) -> None:
        if stored:
            real(**wanted)
        if code is None:
            raise ReadTimeoutError(endpoint_url="https://s3")
        raise ClientError({"Error": {"Code": code}}, "PutObject")

    monkeypatch.setattr(s3, "put_object", put)


@pytest.mark.parametrize("code", ["PreconditionFailed", "SlowDown", None])
def test_a_record_that_was_stored_counts(
    s3: Any, tmp_path: Path, monkeypatch: Any, code: str | None
) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    lost_answer(s3, monkeypatch, code)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    assert shown_in()["trips/c.jpg"] == "Family/c.jpg" and len(records(s3)) == 1


def test_a_record_that_nobody_can_tell_about(s3: Any, tmp_path: Path, monkeypatch: Any) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)

    def refuse(**_: Any) -> None:
        raise EndpointConnectionError(endpoint_url="https://s3")

    with monkeypatch.context() as patch:
        lost_answer(s3, patch, None)
        patch.setattr(s3, "head_object", refuse)
        with pytest.raises(moves.MoveError) as error:
            move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    assert error.value.why is moves.Why.NOT_CERTAIN
    assert shown_in()["trips/c.jpg"] == "trips/c.jpg"
    sync.sync(s3, BUCKET)
    assert shown_in()["trips/c.jpg"] == "Family/c.jpg"  # as the message says


def test_two_moves_at_the_same_moment_end_where_the_records_say(s3: Any, tmp_path: Path) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)

    def one(target: str) -> None:
        with contextlib.suppress(moves.MoveError):  # the other one was first
            move(s3, (target, ""), keys=["data/trips/c.jpg"])

    for turn in range(6):
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(one, [f"A{turn}", f"B{turn}"]))
        with rebuild.rebuild(s3, BUCKET, use_snapshots=False).catalog as rebuilt:
            assert shown(rebuilt) == shown_in()


def test_a_plan_that_is_out_of_date_moves_nothing(s3: Any, tmp_path: Path) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    with catalog.open_read_only() as cat:
        late = moves.plan(cat, BUCKET, ("Late", ""), keys=["data/trips/c.jpg"])
        nothing = moves.plan(cat, BUCKET, ("trips", ""), keys=["data/trips/c.jpg"])
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])

    with pytest.raises(moves.MoveError, match="changed"):
        moves.run(late, s3=s3)
    with pytest.raises(moves.MoveError, match="there already"):
        moves.run(nothing, s3=s3)
    assert len(records(s3)) == 1 and shown_in()["trips/c.jpg"] == "Family/c.jpg"


def test_a_busy_catalog_is_tried_again(s3: Any, tmp_path: Path, monkeypatch: Any) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    real, waits = catalog.Catalog.set_places, []
    monkeypatch.setattr(moves.time, "sleep", waits.append)

    def busy(self: catalog.Catalog, *args: Any) -> int:
        if len(waits) < 2:
            raise catalog.CatalogBusy("busy")
        return real(self, *args)

    monkeypatch.setattr(catalog.Catalog, "set_places", busy)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    assert waits == [1, 2] and shown_in()["trips/c.jpg"] == "Family/c.jpg"

    def always(self: catalog.Catalog, *args: Any) -> int:
        raise catalog.CatalogBusy("busy")

    monkeypatch.setattr(catalog.Catalog, "set_places", always)
    with pytest.raises(moves.MoveError, match="The next sync shows"):
        move(s3, ("Other", ""), keys=["data/trips/c.jpg"])


def test_a_move_is_undone(s3: Any, tmp_path: Path) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    before = shown_in()
    done = move(s3, ("Family", ""), folders=[("trips", "")])
    moves.run(done.back(), s3=s3)
    assert shown_in() == before and len(records(s3)) == 2


@pytest.mark.parametrize("use_snapshots", [True, False])
def test_a_rebuilt_catalog_keeps_the_moves(s3: Any, tmp_path: Path, use_snapshots: bool) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    move(s3, ("Family", ""), folders=[("trips", "Samui")])
    move(s3, ("Work", ""), keys=["data/trips/Samui/a.jpg"])
    move(s3, ("Work", ""), keys=["data/trips/c.jpg"])
    with catalog.open_read_only() as cat:
        moves.run(moves.plan_back(cat, BUCKET, keys=["data/trips/c.jpg"]), s3=s3)

    with rebuild.rebuild(s3, BUCKET, use_snapshots=use_snapshots).catalog as rebuilt:
        assert shown(rebuilt) == shown_in()
        assert shown(rebuilt) == {
            "trips/Samui/a.jpg": "Work/a.jpg",
            "trips/Samui/b.jpg": "Family/Samui/b.jpg",
            "trips/c.jpg": "trips/c.jpg",
        }


def test_a_file_archived_again_later_is_where_it_was_archived(s3: Any, tmp_path: Path) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    real = moves.read(s3, BUCKET).places["data/trips/c.jpg"]
    early = moves.Records({"data/trips/c.jpg": (real[0], real[1], "2019-01-01T00:00:00+00:00")})
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(rebuild.moves, "read", lambda *_: early)
        result = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    with result.catalog as rebuilt:
        assert result.moved == 0 and not changed(rebuilt)


def test_a_place_from_before_a_file_was_archived_again_is_dropped(s3: Any, tmp_path: Path) -> None:
    """A rebuild can start from a snapshot that still holds the place."""
    archive_folder(make_folder(tmp_path / "trips"), s3)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    found = moves.read(s3, BUCKET)
    later = {"data/trips/c.jpg": "2999-01-01T00:00:00+00:00"}
    with catalog.open_catalog() as cat:
        assert moves.apply(cat, BUCKET, found, later) == 1
        assert not changed(cat)


def put_record(s3: Any, name: str, lines: list[Any] | bytes) -> str:
    key = f"_moves/{name}.jsonl.gz"
    body = lines
    if isinstance(lines, list):
        body = gzip.compress("\n".join(json.dumps(line) for line in lines).encode())
    s3.put_object(Bucket=BUCKET, Key=key, Body=body)
    return key


HEAD = {"kind": "icedepot-move", "version": 1}
LINE = {"key": "data/trips/c.jpg", "collection": "Family", "rel_path": "c.jpg"}


@pytest.mark.parametrize(
    "lines",
    [
        b"not gzip",
        gzip.compress(b"{not json"),
        gzip.compress(json.dumps(HEAD).encode())[:-9],
        [7],
        [{"kind": "other"}, LINE],
        [{**HEAD, "version": 2}, LINE],
        [HEAD, {**LINE, "rel_path": "../../c.jpg"}],
        [HEAD, {**LINE, "collection": "a/b"}],
        [HEAD, {**LINE, "key": None}],
        gzip.compress(b"[" * 200_000),
    ],
    ids=["gzip", "json", "cut", "list", "kind", "newer", "outside", "slash", "key", "deep"],
)
def test_a_record_that_is_not_right_is_left_out(s3: Any, lines: Any) -> None:
    put_record(s3, "20261223T060000000000Z-aaaaaa", [HEAD, LINE])
    bad = put_record(s3, "20261223T070000000000Z-bbbbbb", lines)

    found = moves.read(s3, BUCKET)

    assert found.places["data/trips/c.jpg"][:2] == ("Family", "c.jpg")
    assert len(found.problems) == 1 and found.problems[0].startswith(bad)


def test_a_record_is_read_up_to_a_limit(s3: Any, monkeypatch: Any) -> None:
    put_record(s3, "20261223T060000000000Z-aaaaaa", [HEAD, LINE])
    monkeypatch.setattr(moves, "MAX_RECORD_BYTES", 60)
    assert "too large" in moves.read(s3, BUCKET).problems[0]


def test_other_files_and_refusals_are_problems(s3: Any, monkeypatch: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="_moves/readme.txt", Body=b"x")
    assert moves.read(s3, BUCKET).problems == ["_moves/readme.txt: not a move record"]

    put_record(s3, "20261223T060000000000Z-aaaaaa", [HEAD, LINE])

    def refuse(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")

    monkeypatch.setattr(s3, "get_object", refuse)
    found = moves.read(s3, BUCKET)
    assert "cannot be read (AccessDenied)" in found.problems[1] and found.incomplete
    monkeypatch.setattr(s3, "get_paginator", lambda _: refuse())
    assert moves.read(s3, BUCKET).problems == ["_moves/: cannot be listed (AccessDenied)"]


# Two computers


def test_moves_of_two_computers_are_merged(s3: Any, tmp_path: Path) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    archive_folder(make_folder(tmp_path / "trips"), s3, one)
    sync.sync(s3, BUCKET, folder=one)
    sync.sync(s3, BUCKET, folder=two)

    move(s3, ("Family", ""), one, keys=["data/trips/Samui/a.jpg", "data/trips/c.jpg"])
    move(s3, ("Work", ""), two, keys=["data/trips/Samui/b.jpg", "data/trips/c.jpg"])
    assert sync.sync(s3, BUCKET, folder=one).action is sync.Action.UPLOADED
    assert sync.sync(s3, BUCKET, folder=two).action is sync.Action.MERGED
    sync.sync(s3, BUCKET, folder=one)

    assert shown_in(one) == shown_in(two)
    assert shown_in(two) == {
        "trips/Samui/a.jpg": "Family/a.jpg",
        "trips/Samui/b.jpg": "Work/b.jpg",
        "trips/c.jpg": "Work/c.jpg",  # moved last
    }


def test_files_move_while_an_upload_holds_the_lock(s3: Any, tmp_path: Path) -> None:
    app = tmp_path / "app"
    archive_folder(make_folder(tmp_path / "trips"), s3, app)
    held = marker.acquire(s3, BUCKET, device="Computer")

    move(s3, ("Family", ""), app, keys=["data/trips/c.jpg"])

    assert shown_in(app)["trips/c.jpg"] == "Family/c.jpg"
    held.release(None)


def test_a_move_during_a_sync_is_not_lost(s3: Any, tmp_path: Path, monkeypatch: Any) -> None:
    """The bucket's copy is not put over a catalog that changed since the sync looked at it."""
    one, two = tmp_path / "one", tmp_path / "two"
    archive_folder(make_folder(tmp_path / "trips"), s3, one)
    sync.sync(s3, BUCKET, folder=one)
    sync.sync(s3, BUCKET, folder=two)
    move(s3, ("Family", ""), one, keys=["data/trips/c.jpg"])
    sync.sync(s3, BUCKET, folder=one)
    real = sync.snapshot.read

    def slow(*args: Any) -> Any:
        found = real(*args)
        move(s3, ("Work", ""), two, keys=["data/trips/Samui/a.jpg"])
        return found

    monkeypatch.setattr(sync.snapshot, "read", slow)
    with pytest.raises(sync.SyncError, match="Sync again"):
        sync.sync(s3, BUCKET, folder=two)
    monkeypatch.undo()
    assert sync.sync(s3, BUCKET, folder=two).action is sync.Action.MERGED
    assert shown_in(two)["trips/Samui/a.jpg"] == "Work/a.jpg"
    assert shown_in(two)["trips/c.jpg"] == "Family/c.jpg"


def test_a_place_from_the_bucket_that_leads_out_is_not_used(cat: catalog.Catalog) -> None:
    cat._db.execute(
        "UPDATE objects SET shown_collection = '..', shown_path = 'x' "
        "WHERE key = 'data/trips/a.txt'"
    )
    cat._db.execute(
        "UPDATE objects SET shown_collection = 'half' WHERE key = 'data/phone/notes.txt'"
    )
    with catalog.open_in_memory() as local:
        local.replace_bucket(cat, BUCKET)
        assert not changed(local) and local.moved_count(BUCKET) == 0


def test_a_catalog_of_version_5_is_upgraded(tmp_path: Path) -> None:
    with catalog._connect(str(tmp_path / catalog.CATALOG_FILE)) as db:
        for script in catalog.MIGRATIONS[:5]:
            for statement in catalog._statements(script):
                db.execute(statement)
        db.execute(
            "INSERT INTO objects (bucket, key, collection, rel_path, size, sha256, mtime_ns, "
            "status) VALUES (?, 'data/trips/a.txt', 'trips', 'a.txt', 1, 'x', 0, 'verified')",
            (BUCKET,),
        )
        db.execute(f"PRAGMA application_id = {catalog.APPLICATION_ID}")
        db.execute("PRAGMA user_version = 5")
    db.close()

    with catalog.open_catalog(tmp_path) as cat:
        assert shown(cat) == {"trips/a.txt": "trips/a.txt"}
        apply(cat, moves.plan(cat, BUCKET, ("Papers", ""), keys=["data/trips/a.txt"]))
        assert search.search(cat, BUCKET, search.make_query(words="papers")).total == 1


# A catalog that misses records


SAMUI_IN_FAMILY = {
    "trips/Samui/a.jpg": "Family/Samui/a.jpg",
    "trips/Samui/b.jpg": "Family/Samui/b.jpg",
    "trips/c.jpg": "trips/c.jpg",
}


def older_version(monkeypatch: Any) -> Any:
    """An IceDepot from before moves: it reads no records and saves no places."""
    patch = monkeypatch.context()
    entered = patch.__enter__()
    entered.setattr(moves, "catch_up", lambda *_: moves.Followed())
    entered.setattr(moves, "apply", lambda *_: 0)
    return patch


def forget_moves(app: Path) -> None:
    with catalog.open_catalog(app) as cat:
        cat._db.execute("UPDATE objects SET shown_collection = NULL, shown_path = NULL")
        cat._db.execute("DELETE FROM moves")


def two_computers(s3: Any, tmp_path: Path) -> tuple[Path, Path]:
    one, two = tmp_path / "one", tmp_path / "two"
    archive_folder(make_folder(tmp_path / "trips"), s3, one)
    sync.sync(s3, BUCKET, folder=one)
    sync.sync(s3, BUCKET, folder=two)
    return one, two


def archive_more(s3: Any, tmp_path: Path, app: Path) -> None:
    (tmp_path / "trips" / "new.txt").write_bytes(b"new")
    archive_folder(tmp_path / "trips", s3, app)


def test_a_catalog_saved_by_an_older_version_does_not_undo_moves(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    one, two = two_computers(s3, tmp_path)
    move(s3, ("Family", ""), one, folders=[("trips", "Samui")])
    assert sync.sync(s3, BUCKET, folder=one).action is sync.Action.UPLOADED

    archive_more(s3, tmp_path, two)
    patch = older_version(monkeypatch)
    assert sync.sync(s3, BUCKET, folder=two).action is sync.Action.MERGED
    patch.__exit__(None, None, None)
    assert not any(place.startswith("Family") for place in shown_in(two).values())

    result = sync.sync(s3, BUCKET, folder=one)
    assert result.action is sync.Action.DOWNLOADED and result.moved == 2
    assert "2 moved files are back in the folder you chose." in result.summary()
    assert shown_in(one) == {**SAMUI_IN_FAMILY, "trips/new.txt": "trips/new.txt"}
    # The bucket has them too, and nothing is left to do.
    assert sync.sync(s3, BUCKET, folder=one).action is sync.Action.UP_TO_DATE
    third = tmp_path / "three"
    sync.sync(s3, BUCKET, folder=third)
    assert shown_in(third) == shown_in(one)


def test_a_computer_updated_after_archiving_does_not_undo_moves(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    """Its catalog has the new version, but no moves."""
    one, two = two_computers(s3, tmp_path)
    move(s3, ("Family", ""), one, folders=[("trips", "Samui")])
    forget_moves(two)
    archive_more(s3, tmp_path, two)
    result = sync.sync(s3, BUCKET, folder=two)
    assert result.action is sync.Action.UPLOADED and result.moved == 2
    assert shown_in(two) == {**SAMUI_IN_FAMILY, "trips/new.txt": "trips/new.txt"}
    sync.sync(s3, BUCKET, folder=one)
    assert shown_in(one) == shown_in(two)


def test_a_move_that_stopped_before_the_catalog_is_followed_by_the_next_sync(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    sync.sync(s3, BUCKET)
    monkeypatch.setattr(moves, "WRITE_ROWS", 1)
    real, steps = catalog.Catalog.set_places, []

    def stops(self: catalog.Catalog, *args: Any) -> int:
        steps.append(1)
        if len(steps) == 2:
            raise catalog.CatalogError("disk full")
        return real(self, *args)

    with monkeypatch.context() as patch:
        patch.setattr(catalog.Catalog, "set_places", stops)
        with pytest.raises(moves.MoveError):
            move(s3, ("Family", ""), folders=[("trips", "Samui")])
    assert len([1 for place in shown_in().values() if place.startswith("Family")]) == 1

    # The catalog changed, so it is sent, and the rest of the move is followed first.
    result = sync.sync(s3, BUCKET)
    assert result.action is sync.Action.UPLOADED and result.moved == 1
    assert shown_in() == SAMUI_IN_FAMILY


def test_a_record_the_catalog_never_saw_is_followed_when_up_to_date(
    s3: Any, tmp_path: Path
) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    sync.sync(s3, BUCKET)
    put_record(s3, "20261223T060000000000Z-aaaaaa", [HEAD, LINE])
    result = sync.sync(s3, BUCKET)
    assert result.action is sync.Action.UPLOADED and result.moved == 1
    assert "1 moved file is back in the folder you chose." in result.summary()
    assert sync.sync(s3, BUCKET).action is sync.Action.UP_TO_DATE


def test_the_last_move_wins_when_records_are_followed_again(s3: Any, tmp_path: Path) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    move(s3, ("Work", ""), keys=["data/trips/c.jpg"])
    with catalog.open_catalog() as cat:
        assert moves.catch_up(s3, BUCKET, cat) == moves.Followed()
        first = min(cat.move_records(BUCKET))
        cat._db.execute("DELETE FROM moves WHERE record = ?", (first,))
        found = moves.catch_up(s3, BUCKET, cat)
        assert found.moved == 0 and found.changed
        assert shown(cat)["trips/c.jpg"] == "Work/c.jpg"


def test_a_move_made_while_records_are_read_stays(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    put_record(s3, "20261223T060000000000Z-aaaaaa", [HEAD, LINE])
    real, read = moves._read, []

    def slow(*args: Any) -> moves.Records:
        found = real(*args)
        if not read:
            move(s3, ("Work", ""), keys=["data/trips/c.jpg"])
        read.append(1)
        return found

    monkeypatch.setattr(moves, "_read", slow)
    with catalog.open_catalog() as cat:
        moves.catch_up(s3, BUCKET, cat)
        assert len(read) == 2
        assert shown(cat)["trips/c.jpg"] == "Work/c.jpg"


def test_moves_that_never_stop_are_left_to_the_next_sync(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    put_record(s3, "20261223T060000000000Z-aaaaaa", [HEAD, LINE])
    real, targets = moves._read, iter("ABCDEF")

    def slow(*args: Any) -> moves.Records:
        found = real(*args)
        move(s3, (next(targets), ""), keys=["data/trips/c.jpg"])
        return found

    monkeypatch.setattr(moves, "_read", slow)
    with catalog.open_catalog() as cat:
        found = moves.catch_up(s3, BUCKET, cat)
        assert not found.changed and "Sync again" in found.problems[0]
        assert shown(cat)["trips/c.jpg"] == "C/c.jpg"


def test_nothing_is_followed_while_a_record_cannot_be_had(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    """The places of the others could be older than those of the one that is missing."""
    archive_folder(make_folder(tmp_path / "trips"), s3)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    move(s3, ("Work", ""), keys=["data/trips/c.jpg"])
    sync.sync(s3, BUCKET)
    last = records(s3)[-1]
    put_record(s3, "20261223T060000000000Z-aaaaaa", [HEAD])
    real = s3.get_object

    def refuse(**wanted: Any) -> Any:
        if wanted["Key"] == last:
            raise ClientError({"Error": {"Code": "SlowDown"}}, "GetObject")
        return real(**wanted)

    with monkeypatch.context() as patch:
        patch.setattr(s3, "get_object", refuse)
        result = sync.sync(s3, BUCKET)
        assert result.action is sync.Action.UP_TO_DATE
        assert f"{last}: cannot be read (SlowDown)" in result.warnings[0]
        with rebuild.rebuild(s3, BUCKET).catalog as rebuilt:
            assert shown(rebuilt)["trips/c.jpg"] == "Work/c.jpg"
    assert shown_in()["trips/c.jpg"] == "Work/c.jpg"
    assert sync.sync(s3, BUCKET).action is sync.Action.UPLOADED


def test_a_broken_record_is_reported_once_and_a_newer_one_each_time(
    s3: Any, tmp_path: Path
) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    put_record(s3, "20261223T060000000000Z-aaaaaa", b"not gzip")
    with catalog.open_catalog() as cat:
        assert len(moves.catch_up(s3, BUCKET, cat).problems) == 1
        assert moves.catch_up(s3, BUCKET, cat) == moves.Followed()
        put_record(s3, "20261223T070000000000Z-bbbbbb", [{**HEAD, "version": 2}, LINE])
        for _ in range(2):
            found = moves.catch_up(s3, BUCKET, cat)
            assert "newer IceDepot" in found.problems[-1] and not found.changed


def test_records_that_cannot_be_listed_do_not_stop_a_sync(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    sync.sync(s3, BUCKET)

    def refuse(*_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "ListObjectsV2")

    monkeypatch.setattr(moves, "_listed", refuse)
    result = sync.sync(s3, BUCKET)
    assert result.action is sync.Action.UP_TO_DATE
    assert "cannot be compared (AccessDenied)" in result.warnings[0]


def test_a_busy_archive_sends_the_moves_later(s3: Any, tmp_path: Path, monkeypatch: Any) -> None:
    one, two = two_computers(s3, tmp_path)
    move(s3, ("Family", ""), one, folders=[("trips", "Samui")])
    archive_more(s3, tmp_path, two)
    patch = older_version(monkeypatch)
    sync.sync(s3, BUCKET, folder=two)
    patch.__exit__(None, None, None)
    three = tmp_path / "three"
    held = marker.acquire(s3, BUCKET, device="laptop")
    result = sync.sync(s3, BUCKET, folder=three)
    assert result.action is sync.Action.DOWNLOADED and result.moved == 2
    held.release()
    assert sync.sync(s3, BUCKET, folder=three).action is sync.Action.UPLOADED


def test_records_travel_with_one_bucket(s3: Any, tmp_path: Path) -> None:
    archive_folder(make_folder(tmp_path / "trips"), s3)
    move(s3, ("Family", ""), keys=["data/trips/c.jpg"])
    with catalog.open_catalog() as cat, cat.bucket_copy(BUCKET) as copy:
        known = cat.move_records(BUCKET)
        assert list(known.values()) == [True] and copy.move_records(BUCKET) == known
        with catalog.open_in_memory() as other:
            assert other.replace_bucket(copy, BUCKET) == []
            assert other.move_records(BUCKET) == known
            assert other.move_records("another") == {}


def test_a_move_right_after_a_download_is_not_taken_for_synced(
    s3: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    one, two = two_computers(s3, tmp_path)
    archive_more(s3, tmp_path, one)
    sync.sync(s3, BUCKET, folder=one)
    real = catalog.Catalog.replace_bucket

    def then_moved(self: catalog.Catalog, *args: Any) -> Any:
        dropped = real(self, *args)
        move(s3, ("Family", ""), two, keys=["data/trips/c.jpg"])
        return dropped

    with monkeypatch.context() as patch:
        patch.setattr(catalog.Catalog, "replace_bucket", then_moved)
        sync.sync(s3, BUCKET, folder=two)
    assert sync.sync(s3, BUCKET, folder=two).action is sync.Action.UPLOADED
    assert sync.sync(s3, BUCKET, folder=one).action is sync.Action.DOWNLOADED
    assert shown_in(one)["trips/c.jpg"] == "Family/c.jpg"


def test_a_video_moved_apart_from_its_photo_is_listed(cat: catalog.Catalog) -> None:
    """The photo was moved, then its video was archived."""
    add(cat, "live/IMG_9.jpg", collection="trips", bucket=BUCKET, kind=media.PHOTO)
    apply(cat, moves.plan(cat, BUCKET, ("Family", ""), keys=["data/trips/live/IMG_9.jpg"]))
    add(cat, "live/IMG_9.mov", collection="trips", bucket=BUCKET, kind=media.VIDEO, duration_s=2.0)
    left = browse.folder(cat, BUCKET, "trips", "live").files
    assert [item.path for item in left.items] == ["live/IMG_9.mov"]
    photo = browse.folder(cat, BUCKET, "Family", "").files.items[0]
    assert photo.motion is not None and photo.motion.path == "live/IMG_9.mov"
    # Moved again, the photo takes its video along, and they are one again.
    apply(cat, moves.plan(cat, BUCKET, ("Work", ""), keys=["data/trips/live/IMG_9.jpg"]))
    assert [item.name for item in browse.folder(cat, BUCKET, "Work", "").files.items] == [
        "IMG_9.jpg"
    ]
