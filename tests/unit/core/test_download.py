# SPDX-License-Identifier: Apache-2.0
"""Downloads of restored files and free-download mode: specs/restore-downloads.

moto, memory and temporary folders only.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from moto import mock_aws

from icedepot.core import catalog, cost, download, restore
from tests.s3_checksums import BUCKET, REGION, make_bucket

NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
FILES = {
    "a.jpg": b"first file bytes",
    "day 2/b.jpg": b"second file, a bit longer",
    "day 2/c.mov": b"third",
}


def clock() -> datetime:
    return NOW


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def roomy(_path: Path) -> int:
    return 10**12


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.Session(region_name=REGION).client("s3")
        make_bucket(client)
        yield client


@pytest.fixture
def cat(s3: Any) -> Iterator[catalog.Catalog]:
    with catalog.open_in_memory() as found:
        found.start_batch("b1", "Pictures", "trip", bucket=BUCKET)
        for rel, body in FILES.items():
            add(found, s3, rel, body)
        yield found


@pytest.fixture
def store() -> Iterator[restore.Store]:
    with restore.open_in_memory() as found:
        yield found


def add(
    cat: catalog.Catalog, s3: Any, rel: str, body: bytes, digest: str | None = None
) -> catalog.ArchivedObject:
    key = f"data/trip/{rel}"
    s3.put_object(Bucket=BUCKET, Key=key, Body=body, StorageClass="DEEP_ARCHIVE")
    return cat.add_object(
        bucket=BUCKET,
        key=key,
        collection="trip",
        rel_path=rel,
        size=len(body),
        sha256=digest or sha(body),
        mtime_ns=0,
        status=catalog.STATUS_VERIFIED,
    )


def requested(cat: catalog.Catalog, store: restore.Store, s3: Any, *rels: str) -> restore.Basket:
    """A requested basket of ``rels`` (every file when none), restored at once by moto."""
    keys = [f"data/trip/{rel}" for rel in (rels or FILES)]
    store.add_keys(cat, BUCKET, keys, clock)
    basket = restore.request(store, s3, BUCKET, clock=clock).basket
    return restore.check(store, s3, basket.id, clock=clock)


def run(store: restore.Store, s3: Any, basket: restore.Basket, folder: Path, **options: Any) -> Any:
    options.setdefault("disk_free", roomy)
    return download.download(store, s3, basket.id, folder, clock=clock, **options)


# Download and verify


def test_ready_files_are_downloaded_and_verified(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3)
    seen: list[int] = []
    result = run(store, s3, basket, tmp_path / "out", progress=lambda p: seen.append(p.files_done))
    assert result.ok
    assert len(result.verified) == 3
    for rel, body in FILES.items():
        assert (tmp_path / "out" / "trip" / rel).read_bytes() == body
    records = store.downloads(basket.id)
    assert {record.state for record in records.values()} == {restore.VERIFIED}
    assert records["data/trip/a.jpg"].path == str(tmp_path / "out" / "trip" / "a.jpg")
    total = sum(len(body) for body in FILES.values())
    assert result.fetched == total
    assert store.fetched("2026-12") == total
    assert seen[-1] == 3


def test_second_run_skips_verified_files(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3)
    run(store, s3, basket, tmp_path)
    again = run(store, s3, basket, tmp_path)
    assert (again.done_before, again.fetched, again.verified) == (3, 0, [])


def test_files_not_ready_are_counted_not_downloaded(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3)
    store._record(basket.id, [("data/trip/a.jpg", restore.Answer(restore.REQUESTED))])
    result = run(store, s3, basket, tmp_path)
    assert result.not_ready == 1
    assert len(result.verified) == 2
    assert not (tmp_path / "trip" / "a.jpg").exists()


def test_damaged_copy_stays_and_a_new_name_is_used_next_time(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    add(cat, s3, "bad.jpg", b"what S3 holds", digest=sha(b"what was archived"))
    basket = requested(cat, store, s3, "bad.jpg")
    first = run(store, s3, basket, tmp_path)
    damaged = tmp_path / "trip" / "bad.jpg"
    assert first.damaged == [("data/trip/bad.jpg", str(damaged))]
    assert not first.ok
    assert store.downloads(basket.id)["data/trip/bad.jpg"].state == restore.DAMAGED
    second = run(store, s3, basket, tmp_path)
    assert damaged.read_bytes() == b"what S3 holds"
    assert second.damaged == [("data/trip/bad.jpg", str(tmp_path / "trip" / "bad (restored).jpg"))]
    assert second.earlier_damaged == [str(damaged)]
    assert store.downloads(basket.id)["data/trip/bad.jpg"].earlier == (str(damaged),)


def test_same_file_already_there_is_not_downloaded(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "a.jpg")
    (tmp_path / "trip").mkdir()
    (tmp_path / "trip" / "a.jpg").write_bytes(FILES["a.jpg"])
    result = run(store, s3, basket, tmp_path)
    assert result.already == [("data/trip/a.jpg", str(tmp_path / "trip" / "a.jpg"))]
    assert result.fetched == 0
    assert store.downloads(basket.id)["data/trip/a.jpg"].state == restore.VERIFIED


def test_another_file_with_the_name_is_kept(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "a.jpg")
    (tmp_path / "trip").mkdir()
    mine = tmp_path / "trip" / "a.jpg"
    mine.write_bytes(b"the user's own file")
    (tmp_path / "trip" / "a (restored).jpg").write_bytes(b"another one")
    result = run(store, s3, basket, tmp_path)
    assert mine.read_bytes() == b"the user's own file"
    assert (tmp_path / "trip" / "a (restored).jpg").read_bytes() == b"another one"
    assert result.verified == [("data/trip/a.jpg", str(tmp_path / "trip" / "a (restored 2).jpg"))]


def test_unfinished_download_is_resumed(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "day 2/b.jpg")
    body = FILES["day 2/b.jpg"]
    partial = tmp_path / "trip" / "day 2" / "b.jpg"
    partial.parent.mkdir(parents=True)
    partial.write_bytes(body[:10])
    store._download_started(
        basket.id,
        "data/trip/day 2/b.jpg",
        str(partial),
        NOW,
        file_id=download.file_id(partial.stat()),
    )
    result = run(store, s3, basket, tmp_path)
    assert result.verified == [("data/trip/day 2/b.jpg", str(partial))]
    assert partial.read_bytes() == body
    assert result.fetched == len(body) - 10


def test_new_download_records_which_file_it_writes(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "a.jpg")
    run(store, s3, basket, tmp_path)
    record = store.downloads(basket.id)["data/trip/a.jpg"]
    assert record.file_id == download.file_id(Path(record.path).stat())


def test_another_file_at_the_recorded_path_is_never_resumed(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "day 2/b.jpg")
    body = FILES["day 2/b.jpg"]
    there = tmp_path / "trip" / "day 2" / "b.jpg"
    there.parent.mkdir(parents=True)
    other = tmp_path / "trip" / "day 2" / "elsewhere.jpg"
    other.write_bytes(body[:10])
    # The partial file was written as another file (another device and file number) ...
    store._download_started(
        basket.id,
        "data/trip/day 2/b.jpg",
        str(there),
        NOW,
        file_id=download.file_id(other.stat()),
    )
    # ... and what is at the recorded path now is someone's own file of a smaller size.
    there.write_bytes(b"my own")
    result = run(store, s3, basket, tmp_path)
    assert there.read_bytes() == b"my own"
    restored = tmp_path / "trip" / "day 2" / "b (restored).jpg"
    assert result.verified == [("data/trip/day 2/b.jpg", str(restored))]
    assert restored.read_bytes() == body


def test_unfinished_download_from_before_file_ids_is_not_resumed(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "day 2/b.jpg")
    partial = tmp_path / "trip" / "day 2" / "b.jpg"
    partial.parent.mkdir(parents=True)
    partial.write_bytes(FILES["day 2/b.jpg"][:10])
    store._download_started(basket.id, "data/trip/day 2/b.jpg", str(partial), NOW)
    result = run(store, s3, basket, tmp_path)
    assert partial.read_bytes() == FILES["day 2/b.jpg"][:10]
    restored = partial.with_name("b (restored).jpg")
    assert result.verified == [("data/trip/day 2/b.jpg", str(restored))]


def test_unfinished_download_whose_file_is_gone_starts_again(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "a.jpg")
    gone = tmp_path / "trip" / "a.jpg"
    store._download_started(basket.id, "data/trip/a.jpg", str(gone), NOW)
    result = run(store, s3, basket, tmp_path)
    assert result.verified == [("data/trip/a.jpg", str(gone))]
    assert gone.read_bytes() == FILES["a.jpg"]


def test_unsafe_paths_are_refused(tmp_path: Path) -> None:
    def item(collection: str, path: str) -> restore.Item:
        return restore.Item(path, collection, path, 1, "0" * 64, restore.READY)

    assert download.target_path(tmp_path, item("trip", "a/b.jpg")) == tmp_path / "trip/a/b.jpg"
    for collection, path in (
        ("trip", "../outside.jpg"),
        ("..", "a.jpg"),
        ("trip", "/etc/x"),
        ("trip", "a\\..\\b"),
        ("trip", ""),
        ("trip", "a/./b"),
    ):
        assert download.target_path(tmp_path, item(collection, path), "linux") is None
        assert download.target_path(tmp_path, item(collection, path), "darwin") is None
    for collection, path in (
        ("trip", "../outside.jpg"),
        ("..", "a.jpg"),
        ("trip", "/etc/x"),
        ("trip", ""),
        ("trip", "a/./b"),
        ("trip", "a/b\x00c"),
    ):
        assert download.target_path(tmp_path, item(collection, path), "win32") is None


def test_windows_names_are_replaced_at_restore_only(tmp_path: Path) -> None:
    def item(collection: str, path: str) -> restore.Item:
        return restore.Item(path, collection, path, 1, "0" * 64, restore.READY)

    odd = item("trip: day 1", "a\\..\\b/CON.jpg")
    assert download.target_path(tmp_path, odd, "win32") == tmp_path / "trip_ day 1/a_.._b/CON_.jpg"
    assert download.renamed_for_system(odd, "win32")
    assert download.target_path(tmp_path, item("trip", "who?.jpg"), "darwin") == (
        tmp_path / "trip/who?.jpg"
    )
    assert not download.renamed_for_system(item("trip", "who?.jpg"), "darwin")
    assert not download.renamed_for_system(item("trip", "a/b.jpg"), "win32")


def test_restore_to_windows_lists_renamed_files(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    add(cat, s3, "notes: june.txt", b"colon")
    add(cat, s3, "fine.txt", b"fine")
    basket = requested(cat, store, s3, "notes: june.txt", "fine.txt")
    result = run(store, s3, basket, tmp_path / "out", system="win32")
    assert result.ok
    assert len(result.verified) == 2
    written = tmp_path / "out" / "trip" / "notes_ june.txt"
    assert written.read_bytes() == b"colon"
    assert result.renamed == [("data/trip/notes: june.txt", str(written))]


def test_unsafe_item_is_recorded_as_failed(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    add(cat, s3, "../outside.jpg", b"x")
    basket = requested(cat, store, s3, "../outside.jpg")
    result = run(store, s3, basket, tmp_path / "out")
    assert result.failed and "unsafe path" in result.failed[0][1]
    assert not (tmp_path / "outside.jpg").exists()


def test_disk_too_small(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3)
    with pytest.raises(download.DownloadError, match="Not enough free disk space"):
        run(store, s3, basket, tmp_path / "out", disk_free=lambda _path: 5)
    assert not (tmp_path / "out" / "trip").exists()


def test_unknown_or_open_basket(store: restore.Store, s3: Any, tmp_path: Path) -> None:
    with pytest.raises(download.DownloadError, match="No restore basket"):
        download.download(store, s3, "20261201T100000Z-abcdef", tmp_path)
    basket = store.open_basket(BUCKET)
    with pytest.raises(download.DownloadError, match="not requested yet"):
        download.download(store, s3, basket.id, tmp_path)


def test_folder_that_is_a_file(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "a.jpg")
    taken = tmp_path / "taken"
    taken.write_bytes(b"")
    with pytest.raises(download.DownloadError, match="cannot be made"):
        run(store, s3, basket, taken)


class BrokenS3:
    """A client whose GetObject fails, or whose stream breaks after some bytes."""

    def __init__(self, real: Any, error: Exception | None = None, cut: int | None = None) -> None:
        self.real = real
        self.error = error
        self.cut = cut

    def get_object(self, **kwargs: Any) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        answer = dict(self.real.get_object(**kwargs))
        body = answer["Body"].read()

        class Stream:
            def iter_chunks(self, _size: int) -> Iterator[bytes]:
                yield body[:cut]
                raise EndpointConnectionError(endpoint_url="https://s3.example")

        cut = self.cut or 0
        answer["Body"] = Stream()
        return answer


def test_copy_not_restored_is_a_failure(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "a.jpg")
    error = ClientError({"Error": {"Code": "InvalidObjectState", "Message": "x"}}, "GetObject")
    result = run(store, BrokenS3(s3, error=error), basket, tmp_path)
    assert result.failed == [
        ("data/trip/a.jpg", "S3 has no restored copy of it (it may have expired)")
    ]
    assert not (tmp_path / "trip" / "a.jpg").exists()
    assert store.downloads(basket.id)["data/trip/a.jpg"].state == restore.DOWNLOAD_FAILED


def test_broken_stream_can_be_resumed(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "day 2/b.jpg")
    first = run(store, BrokenS3(s3, cut=7), basket, tmp_path)
    assert "Download again to resume" in first.failed[0][1]
    record = store.downloads(basket.id)["data/trip/day 2/b.jpg"]
    assert record.state == restore.DOWNLOADING
    second = run(store, s3, basket, tmp_path)
    assert second.ok and second.verified
    assert Path(record.path).read_bytes() == FILES["day 2/b.jpg"]
    assert store.fetched("2026-12") == len(FILES["day 2/b.jpg"])


# Free allowance and free-download mode


def test_free_allowance_counts_this_months_downloads(store: restore.Store) -> None:
    assert cost.free_download_bytes() == 100 * 10**9
    assert restore.free_left(store, NOW) == 100 * 10**9
    store._add_fetched("2026-12", 30 * 10**9)
    store._add_fetched("2026-11", 99 * 10**9)
    store._add_fetched("2026-12", 0)
    assert restore.free_left(store, NOW) == 70 * 10**9
    store._add_fetched("2026-12", 80 * 10**9)
    assert restore.free_left(store, NOW) == 0
    assert restore.next_month_start(NOW) == date(2027, 1, 1)
    assert restore.next_month_start(datetime(2026, 6, 30, tzinfo=UTC)) == date(2026, 7, 1)
    assert restore.gigabytes(1_500_000_000) == "1.5 GB"


def test_free_download_mode_stops_at_the_allowance(
    cat: catalog.Catalog,
    store: restore.Store,
    s3: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    basket = requested(cat, store, s3)
    monkeypatch.setattr(cost, "free_download_bytes", lambda: len(FILES["a.jpg"]) + 5)
    result = run(store, s3, basket, tmp_path, free_only=True)
    assert [key for key, _path in result.verified] == ["data/trip/a.jpg", "data/trip/day 2/c.mov"]
    assert result.waiting == ["data/trip/day 2/b.jpg"]
    assert result.next_month == date(2027, 1, 1)


def test_free_download_request_splits_the_basket(
    cat: catalog.Catalog, store: restore.Store, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cost, "free_download_bytes", lambda: len(FILES["a.jpg"]) + 5)
    store.add_keys(cat, BUCKET, [f"data/trip/{rel}" for rel in FILES], clock)
    result = restore.request(store, s3, BUCKET, clock=clock, free_only=True)
    assert [item.key for item in result.basket.items] == [
        "data/trip/a.jpg",
        "data/trip/day 2/c.mov",
    ]
    assert result.moved == 1
    document = json.loads(s3.get_object(Bucket=BUCKET, Key=result.basket.basket_key)["Body"].read())
    assert document["keys"] == ["data/trip/a.jpg", "data/trip/day 2/c.mov"]
    rest = store.open_basket(BUCKET)
    assert rest.id == result.next_basket
    assert [item.key for item in rest.items] == ["data/trip/day 2/b.jpg"]
    assert store.pending_bytes("2026-12") == len(FILES["a.jpg"]) + len(FILES["day 2/c.mov"])
    with pytest.raises(restore.RestoreError, match=r"Request again from 2027-01-01"):
        restore.request(store, s3, BUCKET, clock=clock, free_only=True)
    assert [item.key for item in store.open_basket(BUCKET).items] == ["data/trip/day 2/b.jpg"]


def test_pending_bytes_leave_out_verified_downloads(
    cat: catalog.Catalog, store: restore.Store, s3: Any, tmp_path: Path
) -> None:
    basket = requested(cat, store, s3, "a.jpg")
    assert store.pending_bytes("2026-12") == len(FILES["a.jpg"])
    run(store, s3, basket, tmp_path)
    assert store.pending_bytes("2026-12") == 0


def test_free_request_names_a_file_too_big_for_any_month(
    cat: catalog.Catalog, store: restore.Store, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cost, "free_download_bytes", lambda: 3)
    store.add_keys(cat, BUCKET, ["data/trip/a.jpg"], clock)
    with pytest.raises(restore.RestoreError, match="larger than the whole monthly allowance"):
        restore.request(store, s3, BUCKET, clock=clock, free_only=True)


def test_free_mode_does_not_split_a_basket_requested_before(
    cat: catalog.Catalog, store: restore.Store, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    basket = requested(cat, store, s3)
    monkeypatch.setattr(cost, "free_download_bytes", lambda: 0)
    again = restore.request(store, s3, BUCKET, basket.id, clock=clock, free_only=True)
    assert again.moved == 0
    assert again.basket.files == 3


def test_store_migrates_a_version_1_file(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / restore.STORE_FILE
    connection = sqlite3.connect(path)
    connection.executescript(f"BEGIN; {restore._MIGRATIONS[0]} PRAGMA user_version = 1; COMMIT;")
    connection.close()
    with restore.open_store(tmp_path) as store:
        assert store.downloads("x") == {}
        assert store.fetched("2026-12") == 0
