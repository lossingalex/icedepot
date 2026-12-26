# SPDX-License-Identifier: Apache-2.0
"""The restore basket, requests and status: specs/restore-requests. moto and memory only."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from moto import mock_aws

from icedepot.core import browse, catalog, cost, media, restore, search
from tests import browse_fixtures as bf
from tests.s3_checksums import BUCKET, REGION, make_bucket
from tests.unit.setup_stack.test_restore_function import load_function as load_restore_function

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
OTHER = "icedepot-123456789012-eu-west-1"


def clock() -> datetime:
    return NOW


@pytest.fixture
def cat() -> Iterator[catalog.Catalog]:
    with catalog.open_in_memory() as found:
        found.start_batch("b1", "Pictures", "trip", bucket=BUCKET)
        bf.add(
            found,
            "a.jpg",
            collection="trip",
            bucket=BUCKET,
            size=100,
            captured_at="2019-07-02T10:00:00",
            kind=media.PHOTO,
        )
        bf.add(
            found,
            "day 2/b.jpg",
            collection="trip",
            bucket=BUCKET,
            size=200,
            captured_at="2019-07-03T10:00:00",
            kind=media.PHOTO,
        )
        bf.add(
            found,
            "day 2/c.mov",
            collection="trip",
            bucket=BUCKET,
            size=300,
            captured_at="2019-08-01T10:00:00",
            kind=media.VIDEO,
        )
        bf.add(
            found,
            "draft.jpg",
            collection="trip",
            bucket=BUCKET,
            size=50,
            status=catalog.STATUS_UPLOADING,
        )
        bf.add(found, "elsewhere.jpg", collection="trip", bucket=OTHER)
        yield found


@pytest.fixture
def store() -> Iterator[restore.Store]:
    with restore.open_in_memory() as found:
        yield found


KEYS = ("data/trip/a.jpg", "data/trip/day 2/b.jpg", "data/trip/day 2/c.mov")


def ids(cat: catalog.Catalog, *paths: str, bucket: str = BUCKET) -> list[int]:
    found = []
    for path in paths:
        item = cat.object_by_key(f"data/trip/{path}", bucket)
        assert item is not None
        found.append(item.id)
    return found


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.Session(region_name=REGION).client("s3")
        make_bucket(client)
        for key in ("data/trip/a.jpg", "data/trip/day 2/b.jpg", "data/trip/day 2/c.mov"):
            client.put_object(Bucket=BUCKET, Key=key, Body=b"x", StorageClass="DEEP_ARCHIVE")
        yield client


# The basket


def test_add_keeps_only_verified_files_of_the_bucket(
    cat: catalog.Catalog, store: restore.Store
) -> None:
    pending = ids(cat, "draft.jpg")
    other = ids(cat, "elsewhere.jpg", bucket=OTHER)
    result = store.add(cat, BUCKET, [*ids(cat, "a.jpg", "a.jpg"), *pending, *other, 9999])
    assert result.added == 1
    assert result.not_archived == ["data/trip/draft.jpg", "data/trip/elsewhere.jpg", "9999"]
    again = store.add(cat, BUCKET, ids(cat, "a.jpg"))
    assert (again.added, again.already) == (0, 1)
    basket = store.open_basket(BUCKET)
    assert [item.key for item in basket.items] == ["data/trip/a.jpg"]
    assert basket.state == restore.OPEN
    assert basket.bytes == 100
    assert "1 file added to the restore basket." in result.summary()


def test_add_by_key(cat: catalog.Catalog, store: restore.Store) -> None:
    result = store.add_keys(cat, BUCKET, ["data/trip/a.jpg", "data/trip/none.jpg"])
    assert result.added == 1
    assert result.not_archived == ["data/trip/none.jpg"]
    assert "not archived in this bucket" in result.summary()


def test_basket_holds_at_most_the_limit(
    cat: catalog.Catalog, store: restore.Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(restore, "MAX_FILES", 2)
    result = store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg", "day 2/c.mov"))
    assert (result.added, result.left_out) == (2, 1)
    assert "at most 2 files" in result.summary()


def test_remove_and_clear(cat: catalog.Catalog, store: restore.Store) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg", "day 2/c.mov"))
    assert store.remove(BUCKET, ["data/trip/a.jpg", "data/trip/none.jpg"]) == 1
    assert store.open_basket(BUCKET).files == 2
    assert store.clear(BUCKET) == 2
    assert store.open_basket(BUCKET).files == 0
    assert store.remove("other-bucket", ["x"]) == 0
    assert store.clear("other-bucket") == 0


def test_one_open_basket_per_bucket(store: restore.Store) -> None:
    first = store.open_basket(BUCKET, clock)
    assert store.open_basket(BUCKET, clock).id == first.id
    assert store.open_basket(OTHER, clock).id != first.id
    assert restore.valid_basket_id(first.id)
    assert first.id.startswith("20261201T100000Z-")
    assert first.basket_key == f"_restores/{first.id}.json"
    assert not restore.valid_basket_id("../x")


def test_fill_by_folder_month_and_search(cat: catalog.Catalog) -> None:
    def keys(found: list[int]) -> list[str]:
        return [item.key for item in (cat.object_by_id(i) for i in found) if item]

    assert keys(restore.folder_ids(cat, BUCKET, "trip", "day 2")) == [
        "data/trip/day 2/b.jpg",
        "data/trip/day 2/c.mov",
    ]
    assert len(restore.folder_ids(cat, BUCKET, "trip")) == 3
    assert restore.folder_ids(cat, BUCKET, "trip", "day") == []
    assert keys(restore.month_ids(cat, BUCKET, 2019, 7)) == [
        "data/trip/a.jpg",
        "data/trip/day 2/b.jpg",
    ]
    found = restore.search_ids(cat, BUCKET, search.make_query(kinds=["video"]))
    assert keys(found) == ["data/trip/day 2/c.mov"]


def test_a_month_or_a_search_of_several_pages(
    cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browse, "MAX_PAGE_SIZE", 1)
    assert restore.month_ids(cat, BUCKET, 2019, 7) == ids(cat, "a.jpg", "day 2/b.jpg")
    assert restore.month_ids(cat, BUCKET, 2018, 7) == []
    query = search.make_query(folder="trip", limit=1)
    assert sorted(restore.search_ids(cat, BUCKET, query)) == sorted(
        ids(cat, "a.jpg", "day 2/b.jpg", "day 2/c.mov")
    )


def test_a_month_holds_the_videos_of_its_live_photos_too(cat: catalog.Catalog) -> None:
    """Also when they stand together: the page of a month shows them only with their photos."""
    for name in ("x", "y"):
        bf.add(cat, f"{name}.mov", kind="video", duration_s=2.0, mtime="2021-03-01T08:00:00")
        bf.add(cat, f"{name}.heic", kind="photo", mtime="2021-03-05T08:00:00")
    assert len(set(restore.month_ids(cat, bf.BUCKET, 2021, 3))) == 4


def test_a_folder_too_big_for_one_basket_comes_in_several(
    cat: catalog.Catalog, store: restore.Store, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(restore, "MAX_FILES", 2)

    def add(*chosen: str, at: datetime = NOW) -> tuple[int, int, int]:
        whole = restore.folder_ids(cat, BUCKET, "trip")
        done = store.add(cat, BUCKET, ids(cat, *chosen), lambda: at, whole=whole)
        return done.added, done.underway, done.left_out

    assert add() == (2, 0, 1)
    assert add() == (0, 0, 1)  # the same basket: nothing was asked for yet
    restore.request(store, s3, BUCKET, tier="Bulk", days=3, clock=clock)
    assert add() == (1, 2, 0)
    assert [item.path for item in store.open_basket(BUCKET).items] == ["day 2/c.mov"]
    store.clear(BUCKET)
    assert add("a.jpg") == (2, 1, 0)  # chosen by hand: asked for again
    store.clear(BUCKET)
    # Nobody looked at the request since: 2 days to be ready, 3 days kept, the rest of a day.
    assert add(at=NOW + timedelta(days=5)) == (1, 2, 0)
    store.clear(BUCKET)
    assert add(at=NOW + timedelta(days=7)) == (2, 0, 1)


def test_store_on_disk_and_newer_version(tmp_path: Path) -> None:
    with restore.open_store(tmp_path) as store:
        basket_id = store.open_basket(BUCKET).id
    with restore.open_store(tmp_path) as store:
        assert store.open_basket(BUCKET).id == basket_id
    with sqlite3.connect(tmp_path / restore.STORE_FILE) as db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(restore.RestoreError, match="newer IceDepot"):
        restore.open_store(tmp_path)


# Requests


def test_request_writes_the_basket_file_then_restores(
    cat: catalog.Catalog, store: restore.Store, s3: Any
) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg"), clock)
    result = restore.request(store, s3, BUCKET, tier="bulk", days=3, clock=clock)
    assert result.basket_file_written
    assert result.requested + result.ready == 2
    assert result.failed == 0
    basket = result.basket
    assert basket.requested_at == "2026-12-01T10:00:00+00:00"
    assert (basket.tier, basket.days) == ("Bulk", 3)
    assert basket.ready_by == "2026-12-03T10:00:00+00:00"
    document = json.loads(s3.get_object(Bucket=BUCKET, Key=basket.basket_key)["Body"].read())
    assert document["basket"] == basket.id
    assert document["keys"] == ["data/trip/a.jpg", "data/trip/day 2/b.jpg"]
    assert (document["tier"], document["days"], document["bytes"]) == ("Bulk", 3, 300)
    head = s3.head_object(Bucket=BUCKET, Key=basket.basket_key)
    assert head.get("StorageClass", "STANDARD") == "STANDARD"
    # A new open basket starts; the requested one is listed.
    assert store.open_basket(BUCKET).id != basket.id
    assert [b.id for b in store.requested(BUCKET)] == [basket.id]
    # The archived files are unchanged: still in Deep Archive.
    assert s3.head_object(Bucket=BUCKET, Key="data/trip/a.jpg")["StorageClass"] == "DEEP_ARCHIVE"


def test_request_refuses_an_empty_basket_or_bad_values(store: restore.Store, s3: Any) -> None:
    with pytest.raises(restore.RestoreError, match="empty"):
        restore.request(store, s3, BUCKET)
    with pytest.raises(cost.RestoreEstimateError):
        restore.request(store, s3, BUCKET, tier="Expedited")
    with pytest.raises(cost.RestoreEstimateError):
        restore.request(store, s3, BUCKET, days=90)
    with pytest.raises(restore.RestoreError, match="No such"):
        restore.request(store, s3, BUCKET, "20261201T100000Z-abcdef")


def test_file_missing_from_s3_is_recorded_as_failed_and_asked_again(
    cat: catalog.Catalog, store: restore.Store, s3: Any
) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg"), clock)
    s3.delete_object(Bucket=BUCKET, Key="data/trip/a.jpg")
    result = restore.request(store, s3, BUCKET, clock=clock)
    assert result.failed == 1
    item = result.basket.items[0]
    assert item.state == restore.FAILED
    assert item.error == "the file is not in the bucket"
    assert result.basket.state == restore.SOME_FAILED
    s3.put_object(Bucket=BUCKET, Key="data/trip/a.jpg", Body=b"x", StorageClass="DEEP_ARCHIVE")
    again = restore.request(store, s3, BUCKET, result.basket.id, tier="Standard", clock=clock)
    assert not again.basket_file_written
    assert again.failed == 0
    assert again.basket.tier == "Bulk"  # a requested basket keeps its tier


class FakeS3:
    """Answers of a real bucket that moto does not give: in progress, expired, refused."""

    def __init__(self, heads: dict[str, Any], restores: dict[str, Any] | None = None) -> None:
        self.heads = heads
        self.restores = restores or {}
        self.puts: list[str] = []
        self.refuse_markers: Exception | None = None
        self.refuse_deletes: Exception | None = None
        self.deleted: list[str] = []

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        self.puts.append(kwargs["Key"])
        assert kwargs["IfNoneMatch"] == "*"
        if "/ready/" in kwargs["Key"]:
            assert kwargs["Body"] == b""
            if self.refuse_markers:
                raise self.refuse_markers
        return {}

    def delete_objects(self, **kwargs: Any) -> dict[str, Any]:
        if self.refuse_deletes:
            raise self.refuse_deletes
        self.deleted += [one["Key"] for one in kwargs["Delete"]["Objects"]]
        return {}

    def restore_object(self, **kwargs: Any) -> dict[str, Any]:
        found = self.restores.get(kwargs["Key"], 202)
        if isinstance(found, Exception):
            raise found
        return {"ResponseMetadata": {"HTTPStatusCode": found}}

    def head_object(self, **kwargs: Any) -> dict[str, Any]:
        found = self.heads[kwargs["Key"]]
        if isinstance(found, Exception):
            raise found
        return dict(found)


def error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "m"}}, "op")


def requested(cat: catalog.Catalog, store: restore.Store, fake: FakeS3) -> restore.Requested:
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg", "day 2/c.mov"), clock)
    return restore.request(store, fake, BUCKET, clock=clock)


def test_restore_answers(cat: catalog.Catalog, store: restore.Store) -> None:
    fake = FakeS3(
        {},
        {
            "data/trip/a.jpg": error("RestoreAlreadyInProgress"),
            "data/trip/day 2/b.jpg": 200,
            "data/trip/day 2/c.mov": error("InvalidObjectState"),
        },
    )
    result = requested(cat, store, fake)
    states = {item.key: item.state for item in result.basket.items}
    assert states == {
        "data/trip/a.jpg": restore.REQUESTED,
        "data/trip/day 2/b.jpg": restore.READY,
        "data/trip/day 2/c.mov": restore.READY,
    }
    basket_id = result.basket.id
    # S3 sends no restore event for b.jpg and c.mov: the request marks them for the email.
    assert fake.puts == [
        result.basket.basket_key,
        restore.ready_marker_key(basket_id, "data/trip/day 2/b.jpg"),
        restore.ready_marker_key(basket_id, "data/trip/day 2/c.mov"),
    ]
    assert result.unmarked == 0


def test_a_refused_marker_does_not_stop_the_request(
    cat: catalog.Catalog, store: restore.Store, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeS3({}, {"data/trip/a.jpg": 200, "data/trip/day 2/b.jpg": 200})
    fake.refuse_markers = error("AccessDenied")
    result = requested(cat, store, fake)
    assert (result.ready, result.requested, result.unmarked, result.failed) == (2, 1, 2, 0)
    assert "Ready marker of data/trip/a.jpg" in caplog.text


def test_a_marker_already_there_counts(cat: catalog.Catalog, store: restore.Store) -> None:
    fake = FakeS3({}, {"data/trip/a.jpg": 200})
    fake.refuse_markers = error("PreconditionFailed")
    assert requested(cat, store, fake).unmarked == 0


def test_a_marker_not_reached_is_counted(cat: catalog.Catalog, store: restore.Store) -> None:
    fake = FakeS3({}, {"data/trip/a.jpg": 200})
    fake.refuse_markers = EndpointConnectionError(endpoint_url="https://s3.example")
    assert requested(cat, store, fake).unmarked == 1


def test_a_failed_file_does_not_hold_the_email_back(
    cat: catalog.Catalog, store: restore.Store
) -> None:
    fake = FakeS3({}, {KEYS[1]: error("NoSuchKey"), KEYS[2]: error("AccessDenied")})
    result = requested(cat, store, fake)
    assert (result.requested, result.failed, result.unmarked) == (1, 2, 0)
    marks = [restore.ready_marker_key(result.basket.id, key) for key in KEYS[1:]]
    assert fake.puts[1:] == marks and fake.deleted == []
    # Asked for again: the email waits for them now, so their markers go first.
    fake.restores = {KEYS[2]: error("AccessDenied")}
    again = restore.request(store, fake, BUCKET, result.basket.id, clock=clock)
    assert (again.requested, again.failed) == (1, 1)
    # The email of the other file may be sent already: this file gets one of its own.
    sent = f"_restores/{result.basket.id}.sent"
    assert fake.deleted == [*marks, sent]
    assert fake.puts[len(marks) + 1 :] == [result.basket.basket_key, marks[1]]
    fake.restores = dict.fromkeys(KEYS, error("AccessDenied"))
    restore.request(store, fake, BUCKET, result.basket.id, clock=clock)
    assert fake.deleted == [*marks, sent, marks[1]]  # nothing will come: no second email
    # A marker that stays only lets the email come too early.
    fake.restores, fake.refuse_deletes = {}, error("AccessDenied")
    assert restore.request(store, fake, BUCKET, result.basket.id, clock=clock).requested == 1


def test_a_file_there_at_the_second_request_brings_no_email(
    cat: catalog.Catalog, store: restore.Store
) -> None:
    """S3 sends no event for it. Without ``.sent``, a file of another basket could bring the
    email of this one once more, long after its copies ended."""
    fake = FakeS3({}, {KEYS[2]: error("SlowDown")})
    result = requested(cat, store, fake)
    fake.restores = {KEYS[2]: 200}
    assert restore.request(store, fake, BUCKET, result.basket.id, clock=clock).ready == 1
    assert fake.deleted == [restore.ready_marker_key(result.basket.id, KEYS[2])]


def test_no_marks_when_every_file_failed_or_aws_is_gone(
    cat: catalog.Catalog, store: restore.Store
) -> None:
    gone = EndpointConnectionError(endpoint_url="https://s3.example")
    fake = FakeS3({}, dict.fromkeys(KEYS, gone))
    result = requested(cat, store, fake)
    assert result.failed == 3 and len(fake.puts) == 1  # nothing will come: no email to send
    fake.restores = dict.fromkeys(KEYS[1:], gone)
    fake.refuse_markers = gone
    again = restore.request(store, fake, BUCKET, result.basket.id, clock=clock)
    assert (again.failed, again.unmarked) == (2, 2)
    assert len(fake.puts) == 3  # the basket file, and one marker: the other is not tried


def test_files_that_left_the_archive_leave_the_basket(
    cat: catalog.Catalog, store: restore.Store
) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg", "day 2/c.mov"), clock)
    assert store.tidy(cat, BUCKET) == 0
    a, b = ids(cat, "a.jpg", "day 2/b.jpg")
    cat.set_status(a, catalog.STATUS_MISSING)
    cat.remove_objects([b])
    assert store.tidy(cat, BUCKET) == 2 and store.tidy(cat, BUCKET) == 0
    assert [item.key for item in store.open_basket(BUCKET).items] == [KEYS[2]]


def test_a_lost_catalog_does_not_empty_the_basket(
    cat: catalog.Catalog, store: restore.Store, tmp_path: Path
) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg"), clock)
    with catalog.open_catalog(tmp_path / "new") as empty:
        assert store.tidy(empty, BUCKET) == 0


def test_ready_marker_key_matches_the_email_function() -> None:
    function = load_restore_function()
    for key in ("data/trip/a.jpg", "data/photos/Été 2026/plage à midi.jpg"):
        expected = function.marker(f"_restores/{'B' * 6}", key)
        assert restore.ready_marker_key("B" * 6, key) == expected


def test_already_restored_files_are_marked_in_the_bucket(
    cat: catalog.Catalog, store: restore.Store, s3: Any
) -> None:
    request = {"Days": 1, "GlacierJobParameters": {"Tier": "Bulk"}}
    s3.restore_object(Bucket=BUCKET, Key="data/trip/a.jpg", RestoreRequest=request)
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg"), clock)
    result = restore.request(store, s3, BUCKET, clock=clock)
    again = restore.request(store, s3, BUCKET, result.basket.id, clock=clock)
    assert again.unmarked == 0  # ready files are not asked again
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix=f"_restores/{result.basket.id}/ready/")
    # moto answers 200 for the file restored before, 202 for the other one.
    assert [item["Key"] for item in listed["Contents"]] == [
        restore.ready_marker_key(result.basket.id, "data/trip/a.jpg")
    ]
    assert s3.head_object(Bucket=BUCKET, Key="data/trip/a.jpg")["StorageClass"] == "DEEP_ARCHIVE"


def test_access_denied_is_said_plainly(cat: catalog.Catalog, store: restore.Store) -> None:
    fake = FakeS3({}, {"data/trip/a.jpg": error("AccessDenied")})
    result = requested(cat, store, fake)
    failed = [item for item in result.basket.items if item.state == restore.FAILED]
    assert [item.error for item in failed] == [
        "S3 refused it: the IceDepot role may not do this (AccessDenied)"
    ]


# Status


def test_parse_restore_header() -> None:
    assert restore.parse_restore_header(None) is None
    assert restore.parse_restore_header('ongoing-request="true"') == restore.RestoreHeader(
        True, None
    )
    found = restore.parse_restore_header(
        'ongoing-request="false", expiry-date="Fri, 04 Dec 2026 00:00:00 GMT"'
    )
    assert found == restore.RestoreHeader(False, datetime(2026, 12, 4, tzinfo=UTC))
    assert restore.parse_restore_header('ongoing-request="false", expiry-date="soon"') == (
        restore.RestoreHeader(False, None)
    )


def test_check_reads_each_file(cat: catalog.Catalog, store: restore.Store) -> None:
    deep = {"StorageClass": "DEEP_ARCHIVE"}
    fake = FakeS3(
        {
            "data/trip/a.jpg": {**deep, "Restore": 'ongoing-request="true"'},
            "data/trip/day 2/b.jpg": {
                **deep,
                "Restore": 'ongoing-request="false", expiry-date="Fri, 04 Dec 2026 00:00:00 GMT"',
            },
            "data/trip/day 2/c.mov": EndpointConnectionError(endpoint_url="https://s3"),
        }
    )
    basket = requested(cat, store, fake).basket
    checked = restore.check(store, fake, basket.id, clock=clock)
    states = {item.key: (item.state, item.expires_at, item.error) for item in checked.items}
    assert states["data/trip/a.jpg"] == (restore.REQUESTED, None, None)
    assert states["data/trip/day 2/b.jpg"] == (
        restore.READY,
        "2026-12-04T00:00:00+00:00",
        None,
    )
    state, _, problem = states["data/trip/day 2/c.mov"]
    assert state == restore.REQUESTED
    assert problem is not None and problem.startswith("Not checked:")
    assert checked.state == restore.PARTLY_READY
    assert checked.checked_at == "2026-12-01T10:00:00+00:00"
    assert checked.earliest_expiry == "2026-12-04T00:00:00+00:00"


def test_expiry_and_files_out_of_deep_archive(cat: catalog.Catalog, store: restore.Store) -> None:
    deep = {"StorageClass": "DEEP_ARCHIVE"}
    fake = FakeS3(
        {
            "data/trip/a.jpg": {
                **deep,
                "Restore": 'ongoing-request="false", expiry-date="Fri, 04 Dec 2026 00:00:00 GMT"',
            },
            "data/trip/day 2/b.jpg": {"StorageClass": "STANDARD"},
            "data/trip/day 2/c.mov": deep,
        }
    )
    basket = requested(cat, store, fake).basket
    first = restore.check(store, fake, basket.id, clock=clock)
    states = {item.key: item.state for item in first.items}
    assert states["data/trip/day 2/b.jpg"] == restore.READY
    assert states["data/trip/day 2/c.mov"] == restore.REQUESTED
    assert "S3 shows no restore" in str(
        next(item.error for item in first.items if item.key.endswith("c.mov"))
    )
    # A week later the copy is gone: the header disappears.
    fake.heads["data/trip/a.jpg"] = deep
    later = restore.check(store, fake, basket.id, clock=lambda: NOW + timedelta(days=7))
    assert {item.key: item.state for item in later.items}["data/trip/a.jpg"] == restore.EXPIRED


def test_check_an_open_or_unknown_basket(store: restore.Store) -> None:
    basket = store.open_basket(BUCKET)
    with pytest.raises(restore.RestoreError, match="not requested yet"):
        restore.check(store, FakeS3({}), basket.id)
    with pytest.raises(restore.RestoreError, match="No restore basket"):
        restore.check(store, FakeS3({}), "20261201T100000Z-abcdef")


def test_moto_restore_is_ready_at_once(cat: catalog.Catalog, store: restore.Store, s3: Any) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg"), clock)
    basket = restore.request(store, s3, BUCKET).basket
    checked = restore.check(store, s3, basket.id)
    assert checked.state == restore.ALL_READY
    assert checked.items[0].expires_at is not None


def test_basket_states() -> None:
    def basket(*states: str, requested: str | None = "t") -> restore.Basket:
        items = [restore.Item(f"k{i}", "c", "p", 1, "s", state) for i, state in enumerate(states)]
        return restore.Basket("i", BUCKET, "t", requested, "Bulk", 7, None, None, items)

    assert basket(restore.IN_BASKET, requested=None).state == restore.OPEN
    assert basket(restore.REQUESTED).state == restore.WAITING
    assert basket(restore.READY, restore.READY).state == restore.ALL_READY
    assert basket(restore.EXPIRED).state == restore.ALL_EXPIRED
    assert basket(restore.READY, restore.EXPIRED).state == restore.PARTLY_READY
    assert basket(restore.READY, restore.FAILED).state == restore.SOME_FAILED


def test_estimate(cat: catalog.Catalog, store: restore.Store) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg"))
    basket = store.open_basket(BUCKET)
    found = restore.estimate(basket, "us-east-1", "Standard", 2)
    assert found is not None
    assert (found.files, found.bytes, found.tier, found.days) == (2, 300, "Standard", 2)
    assert restore.estimate(basket, "xx-nowhere-1", "Bulk", 7) is None
    assert restore.estimate(basket, None, "Bulk", 7) is None
    with pytest.raises(cost.RestoreEstimateError):
        restore.estimate(basket, None, "Fast", 7)


def test_s3_message_text_is_not_shown(cat: catalog.Catalog, store: restore.Store) -> None:
    refused = ClientError(
        {"Error": {"Code": "SlowDown", "Message": "details from /some/where"}}, "RestoreObject"
    )
    fake = FakeS3({}, {"data/trip/a.jpg": refused})
    result = requested(cat, store, fake)
    (failed,) = [item for item in result.basket.items if item.state == restore.FAILED]
    assert failed.error == "S3 refused it (SlowDown)"


def test_a_refused_check_keeps_what_was_recorded(
    cat: catalog.Catalog, store: restore.Store
) -> None:
    deep = {"StorageClass": "DEEP_ARCHIVE"}
    ready = 'ongoing-request="false", expiry-date="Fri, 04 Dec 2026 00:00:00 GMT"'
    fake = FakeS3(
        {
            "data/trip/a.jpg": {**deep, "Restore": ready},
            "data/trip/day 2/b.jpg": {**deep, "Restore": ready},
            "data/trip/day 2/c.mov": {**deep, "Restore": ready},
        }
    )
    basket = requested(cat, store, fake).basket
    restore.check(store, fake, basket.id, clock=clock)
    # The sign-in ran out, S3 slows down, and one file is gone from the bucket.
    fake.heads["data/trip/a.jpg"] = error("ExpiredToken")
    fake.heads["data/trip/day 2/b.jpg"] = error("SlowDown")
    fake.heads["data/trip/day 2/c.mov"] = error("404")
    checked = restore.check(store, fake, basket.id, clock=clock)
    states = {item.key: item for item in checked.items}
    for key in ("data/trip/a.jpg", "data/trip/day 2/b.jpg"):
        assert states[key].state == restore.READY
        assert states[key].expires_at == "2026-12-04T00:00:00+00:00"
        assert (states[key].error or "").startswith("Not checked:")
    assert states["data/trip/day 2/c.mov"].state == restore.FAILED


def test_a_basket_file_left_by_a_stopped_request_gets_a_new_id(
    cat: catalog.Catalog, store: restore.Store, s3: Any
) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg"), clock)
    old = store.open_basket(BUCKET)
    # An earlier request wrote the basket file, then stopped before marking it requested.
    s3.put_object(
        Bucket=BUCKET,
        Key=old.basket_key,
        Body=restore.basket_document(old, "Bulk", 7, clock()),
    )
    store.add(cat, BUCKET, ids(cat, "day 2/b.jpg"), clock)
    result = restore.request(store, s3, BUCKET, clock=clock)
    assert result.basket_file_written
    assert result.basket.id != old.id
    assert store.basket(old.id) is None
    document = json.loads(s3.get_object(Bucket=BUCKET, Key=result.basket.basket_key)["Body"].read())
    assert document["keys"] == ["data/trip/a.jpg", "data/trip/day 2/b.jpg"]
    assert len(result.basket.items) == 2
    assert [b.id for b in store.requested(BUCKET)] == [result.basket.id]


def test_file_states(cat: catalog.Catalog, store: restore.Store, s3: Any) -> None:
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg", "day 2/c.mov"))
    assert restore.file_states(store, BUCKET, NOW) == {}  # still in the basket
    asked = restore.request(store, s3, BUCKET, tier="Bulk", days=3, clock=clock)
    a, b, c = (f"data/trip/{name}" for name in ("a.jpg", "day 2/b.jpg", "day 2/c.mov"))
    soon, late = (NOW + timedelta(days=1)).isoformat(), (NOW + timedelta(days=5)).isoformat()
    with store._db as raw:
        raw.execute("UPDATE items SET state = 'requested', expires_at = NULL")
        raw.execute("UPDATE items SET state = 'ready', expires_at = ? WHERE key = ?", (soon, b))
        raw.execute("UPDATE items SET state = 'failed' WHERE key = ?", (c,))
    states = restore.file_states(store, BUCKET, NOW)
    assert {key: state.state for key, state in states.items()} == {a: "requested", b: "ready"}
    assert states[b] == restore.FileState("ready", soon, asked.basket.id)
    assert states[a].until == asked.basket.ready_by
    assert restore.file_states(store, OTHER, NOW) == {}

    # A second request for the same files: the ready copy that lasts longest is shown.
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg"))
    later = store.open_basket(BUCKET, clock)
    with store._db as raw:
        raw.execute("UPDATE baskets SET requested_at = ? WHERE id = ?", (soon, later.id))
        raw.execute(
            "UPDATE items SET state = 'ready', expires_at = ? WHERE basket_id = ?",
            (late, later.id),
        )
    states = restore.file_states(store, BUCKET, NOW)
    assert (states[a].state, states[b].until) == ("ready", late)
    after = restore.file_states(store, BUCKET, NOW + timedelta(days=2))
    assert after[b].until == late
    assert b not in restore.file_states(store, BUCKET, NOW + timedelta(days=9))


def test_a_refused_file_asked_for_again_later(
    cat: catalog.Catalog, store: restore.Store, s3: Any
) -> None:
    """Its restore counts from then, not from the first request of its basket."""
    store.add(cat, BUCKET, ids(cat, "a.jpg", "day 2/b.jpg"))
    asked = restore.request(store, s3, BUCKET, tier="Bulk", days=3, clock=clock)
    a, b = "data/trip/a.jpg", "data/trip/day 2/b.jpg"
    with store._db as raw:
        raw.execute("UPDATE items SET state = 'requested', expires_at = NULL")
        raw.execute("UPDATE items SET state = 'failed' WHERE key = ?", (b,))
    later = NOW + timedelta(days=10)
    with store._db as raw:
        raw.execute(
            "UPDATE items SET state = 'requested', requested_at = ? WHERE key = ?",
            (later.isoformat(), b),
        )
    states = restore.file_states(store, BUCKET, later)
    assert states == {
        b: restore.FileState(
            "requested", (later + timedelta(hours=48)).isoformat(), asked.basket.id
        )
    }
    assert a not in states
    assert restore.file_states(store, BUCKET, later + timedelta(days=6)) == {}


def _basket(*items: restore.Item) -> restore.Basket:
    when = NOW.isoformat()
    return restore.Basket("b", BUCKET, when, when, "Bulk", 7, when, None, list(items))


def _item(
    path: str, state: str = restore.REQUESTED, collection: str = "trip", ends: str | None = None
) -> restore.Item:
    key = f"data/{collection}/{path}"
    return restore.Item(key, collection, path, 10, "0" * 64, state, expires_at=ends)


def test_basket_name() -> None:
    assert restore.basket_name(_basket()) == "0 files"
    assert restore.basket_name(_basket(_item("day 2/b.jpg"))) == "b.jpg"
    two = [_item("a.jpg"), _item("b.jpg")]
    assert restore.basket_name(_basket(*two)) == "2 files from trip"
    three = [*two, _item("c.jpg", collection="home")]
    assert restore.basket_name(_basket(*three)) == "3 files from trip and home"
    four = [*three, _item("d.jpg", collection="work")]
    assert restore.basket_name(_basket(*four)) == "4 files from trip and 2 other folders"


def test_standing_counts_each_file_at_its_furthest_step() -> None:
    later, sooner = ((NOW + timedelta(days=days)).isoformat() for days in (5, 2))
    past = (NOW - timedelta(days=1)).isoformat()
    ready = _item("ready.jpg", restore.READY, ends=later)
    soon = _item("soon.jpg", restore.READY, ends=sooner)
    fetched = _item("fetched.jpg", restore.READY, ends=past)
    ended = _item("ended.jpg", restore.READY, ends=past)
    expired = _item("expired.jpg", restore.EXPIRED)
    failed = _item("failed.jpg", restore.FAILED)
    waiting = _item("waiting.jpg")
    records = {
        fetched.key: restore.Download(fetched.key, "/x", restore.VERIFIED, past),
        # A damaged copy is not a downloaded file: the restored copy can still be fetched.
        soon.key: restore.Download(soon.key, "/y", restore.DAMAGED, past),
    }
    found = restore.standing(
        _basket(ready, soon, fetched, ended, expired, failed, waiting), records, NOW
    )
    assert (found.restoring, found.ready, found.downloaded) == (1, 2, 1)
    assert (found.ended, found.failed, found.bytes) == (2, 1, 20)
    assert found.ends == sooner
    assert found.again == (ended.key, expired.key, failed.key)
    assert found.step == "ready"
    assert restore.standing(_basket(waiting, ended), {}, NOW).step == "restoring"
    assert restore.standing(_basket(fetched, ended), records, NOW).step == "ended"
    assert restore.standing(_basket(fetched), records, NOW).step == "downloaded"
