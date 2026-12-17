# SPDX-License-Identifier: Apache-2.0
"""icedepot.json, the catalog generation and the write lock: specs/bucket-files. moto only."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import bucket_files, marker
from tests.s3_checksums import BUCKET, REGION, make_bucket

START = datetime(2026, 12, 17, 14, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, moment: datetime = START) -> None:
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


def stored(s3: Any) -> dict[str, Any]:
    body = s3.get_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)["Body"].read()
    document: dict[str, Any] = json.loads(body)
    return document


def put(s3: Any, document: object) -> None:
    body = document if isinstance(document, bytes) else json.dumps(document).encode()
    s3.put_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY, Body=body)


def lock_of(device: str, expires: datetime) -> dict[str, str]:
    return {
        "id": "0badf00d",
        "device": device,
        "since": marker.format_time(expires - timedelta(minutes=15)),
        "expires": marker.format_time(expires),
    }


def document(lock: object = None, catalog: object = None, version: int = 1) -> dict[str, Any]:
    return {
        "icedepot": "bucket marker",
        "layout_version": version,
        "catalog": catalog,
        "lock": lock,
        "updated_by": "IceDepot 0.0.1",
    }


def test_device_name() -> None:
    assert marker.device_name("studio-mac.local") == "studio-mac.local"
    assert marker.device_name("Café <laptop>\n") == "Caf laptop"
    assert marker.device_name("") == marker.UNKNOWN_DEVICE
    assert marker.device_name("&&&") == marker.UNKNOWN_DEVICE
    assert len(marker.device_name("x" * 200)) == 63
    assert marker.device_name()  # this computer


def test_first_lock_creates_the_marker(s3: Any) -> None:
    held = marker.acquire(s3, BUCKET, device="studio", clock=FakeClock())
    assert held.took_over is None
    assert stored(s3) == {
        "icedepot": "bucket marker",
        "layout_version": 1,
        "catalog": None,
        "lock": {
            "id": held.lock.id,
            "device": "studio",
            "since": "2026-12-17T14:00:00Z",
            "expires": "2026-12-17T14:15:00Z",
        },
        "updated_by": stored(s3)["updated_by"],
    }
    assert stored(s3)["updated_by"].startswith("IceDepot ")
    head = s3.head_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)
    assert head["ContentType"] == "application/json"
    assert head.get("StorageClass", "STANDARD") == "STANDARD"
    info = marker.CatalogInfo(1, "_catalog/catalog-x.sqlite.gz", "studio", "2026-12-17T14:05:00Z")
    assert held.release(info)
    after = stored(s3)
    assert after["lock"] is None
    assert after["catalog"] == {
        "generation": 1,
        "snapshot": "_catalog/catalog-x.sqlite.gz",
        "device": "studio",
        "saved_at": "2026-12-17T14:05:00Z",
    }
    assert marker.load(s3, BUCKET).marker.generation == 1


def test_release_without_catalog_keeps_the_catalog_block(s3: Any) -> None:
    catalog = {"generation": 7, "snapshot": "k", "device": "d", "saved_at": "2026-01-01T00:00:00Z"}
    put(s3, document(catalog=catalog))
    held = marker.acquire(s3, BUCKET, device="studio")
    assert held.marker.generation == 7
    assert held.release()
    assert stored(s3)["catalog"] == catalog
    assert held.release()  # a second release writes nothing


def test_lock_held_by_another_computer_is_busy(s3: Any) -> None:
    put(s3, document(lock=lock_of("laptop", START + timedelta(minutes=10))))
    with pytest.raises(marker.LockBusy) as busy:
        marker.acquire(s3, BUCKET, device="studio", clock=FakeClock())
    assert busy.value.lock is not None and busy.value.lock.device == "laptop"
    assert "in use by laptop" in str(busy.value)
    assert "until 2026-12-17T14:10:00Z" in str(busy.value)
    with pytest.raises(marker.LockBusy):
        marker.check(s3, BUCKET, now=START)
    assert stored(s3)["lock"]["device"] == "laptop"


def test_expired_lock_is_taken_over(s3: Any) -> None:
    put(s3, document(lock=lock_of("laptop", START - timedelta(minutes=20))))
    marker.check(s3, BUCKET, now=START)
    held = marker.acquire(s3, BUCKET, device="studio", clock=FakeClock())
    assert held.took_over is not None and held.took_over.device == "laptop"
    assert stored(s3)["lock"]["device"] == "studio"


def test_two_computers_cannot_both_take_the_lock(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both read the same version; only the first write on that version succeeds."""
    real_load = marker.load
    rival: list[marker.Held] = []

    def load_then_rival(client: Any, bucket: str) -> marker.Found:
        found = real_load(client, bucket)
        if not rival:
            rival.append(None)  # type: ignore[arg-type]
            monkeypatch.setattr(marker, "load", real_load)
            rival[0] = marker.acquire(client, bucket, device="laptop", clock=FakeClock())
            monkeypatch.setattr(marker, "load", load_then_rival)
        return found

    monkeypatch.setattr(marker, "load", load_then_rival)
    with pytest.raises(marker.LockBusy) as busy:
        marker.acquire(s3, BUCKET, device="studio", clock=FakeClock())
    assert busy.value.lock is not None and busy.value.lock.device == "laptop"
    assert stored(s3)["lock"]["id"] == rival[0].lock.id


def test_constant_conflicts_end_as_busy(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def always(*_: Any, **__: Any) -> str:
        raise bucket_files.Conflict("changed")

    monkeypatch.setattr(bucket_files, "write", always)
    with pytest.raises(marker.LockBusy, match="at the same time"):
        marker.acquire(s3, BUCKET, device="studio")


def test_renew_pushes_the_expiry(s3: Any) -> None:
    clock = FakeClock()
    held = marker.acquire(s3, BUCKET, device="studio", clock=clock)
    clock.moment = START + timedelta(minutes=14)
    assert held.renew()
    assert stored(s3)["lock"]["expires"] == "2026-12-17T14:29:00Z"
    assert held.lock.expires == "2026-12-17T14:29:00Z"
    # Another computer at minute 20 still sees it busy.
    with pytest.raises(marker.LockBusy):
        marker.check(s3, BUCKET, now=START + timedelta(minutes=20))


def test_renew_after_an_unrelated_write_reads_again(s3: Any) -> None:
    clock = FakeClock()
    held = marker.acquire(s3, BUCKET, device="studio", clock=clock)
    # The same lock written again (for example by a slow earlier renew): ETag changes.
    current = stored(s3)
    current["updated_by"] = "IceDepot elsewhere"
    put(s3, current)
    assert held.renew()
    assert stored(s3)["lock"]["id"] == held.lock.id


def test_lost_lock_is_not_released(s3: Any) -> None:
    clock = FakeClock()
    held = marker.acquire(s3, BUCKET, device="studio", clock=clock)
    # Not renewed for 20 minutes: another computer takes the expired lock over.
    later = FakeClock(START + timedelta(minutes=20))
    other = marker.acquire(s3, BUCKET, device="laptop", clock=later)
    assert not held.renew()
    assert held.lost
    assert not held.release(marker.CatalogInfo(9, "k", "studio", "2026-12-17T14:05:00Z"))
    assert stored(s3)["lock"]["id"] == other.lock.id
    assert stored(s3)["catalog"] is None


def test_keep_alive_renews_in_the_background(s3: Any) -> None:
    clock = FakeClock()
    held = marker.acquire(s3, BUCKET, device="studio", clock=clock)
    renewed = threading.Event()
    real_renew = held.renew

    def renew() -> bool:
        clock.moment = START + timedelta(minutes=5)
        result = real_renew()
        renewed.set()
        return result

    held.renew = renew  # type: ignore[method-assign]
    with held.keep_alive(every=timedelta(milliseconds=10)):
        assert renewed.wait(5)
    assert stored(s3)["lock"]["expires"] == "2026-12-17T14:20:00Z"
    assert held.release()


def test_keep_alive_records_renew_errors(s3: Any) -> None:
    held = marker.acquire(s3, BUCKET, device="studio")
    failed = threading.Event()

    def renew() -> bool:
        failed.set()
        raise marker.MarkerError("S3 refused to write icedepot.json (InternalError)")

    held.renew = renew  # type: ignore[method-assign]
    with held.keep_alive(every=timedelta(milliseconds=10)):
        assert failed.wait(5)
    assert held.renew_error == "S3 refused to write icedepot.json (InternalError)"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (b"{not json", "not valid JSON"),
        (b"\xff\xfe", "not valid JSON"),
        (json.dumps([1]).encode(), "not an IceDepot bucket marker"),
        (json.dumps({"icedepot": "other"}).encode(), "not an IceDepot bucket marker"),
        (json.dumps({"icedepot": "bucket marker"}).encode(), "no layout version"),
        (json.dumps(document(version=True)).encode(), "no layout version"),  # type: ignore[arg-type]
        (json.dumps(document(lock="x")).encode(), "lock is not an object"),
        (json.dumps(document(lock={"id": "1"})).encode(), "device is missing"),
        (json.dumps(document(catalog=[])).encode(), "catalog is not an object"),
        (json.dumps(document(catalog={"generation": -1})).encode(), "not a whole number"),
        (
            json.dumps(
                document(lock={"id": "1", "device": "d", "since": "yesterday", "expires": "x"})
            ).encode(),
            "is not a UTC time",
        ),
    ],
)
def test_unreadable_marker(s3: Any, body: bytes, reason: str) -> None:
    put(s3, body)
    with pytest.raises(marker.Unreadable, match=reason) as unreadable:
        marker.acquire(s3, BUCKET, device="studio")
    assert "Run `icedepot unlock`" in str(unreadable.value)
    with pytest.raises(marker.Unreadable):
        marker.check(s3, BUCKET)
    assert s3.get_object(Bucket=BUCKET, Key=bucket_files.MARKER_KEY)["Body"].read() == body
    marker.replace_unreadable(s3, BUCKET, unreadable.value.etag)
    assert stored(s3)["lock"] is None
    assert marker.load(s3, BUCKET).marker.catalog is None


def test_newer_layout_is_never_written(s3: Any) -> None:
    put(s3, document(version=2, lock={"anything": "new"}))
    with pytest.raises(marker.NewerLayout, match="layout version 2"):
        marker.acquire(s3, BUCKET, device="studio")
    with pytest.raises(marker.NewerLayout, match="Update IceDepot"):
        marker.check(s3, BUCKET)
    assert stored(s3)["layout_version"] == 2


def test_remove_lock_keeps_the_catalog(s3: Any) -> None:
    catalog = {"generation": 3, "snapshot": "k", "device": "d", "saved_at": "2026-01-01T00:00:00Z"}
    put(s3, document(lock=lock_of("laptop", START), catalog=catalog))
    found = marker.load(s3, BUCKET)
    marker.remove_lock(s3, BUCKET, found)
    assert stored(s3)["lock"] is None
    assert stored(s3)["catalog"] == catalog
    with pytest.raises(marker.MarkerError, match="changed meanwhile"):
        marker.remove_lock(s3, BUCKET, found)  # stale version
    marker.remove_lock(s3, BUCKET, marker.Found(marker.Marker(), None))  # nothing there


def test_replace_unreadable_on_a_stale_version(s3: Any) -> None:
    put(s3, b"{bad")
    with pytest.raises(marker.MarkerError, match="changed meanwhile"):
        marker.replace_unreadable(s3, BUCKET, '"stale"')


def test_read_errors_become_marker_errors(s3: Any) -> None:
    from botocore.exceptions import ClientError

    def fail(**_: Any) -> None:
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "GetObject")

    s3.meta.events.register("before-call.s3.GetObject", fail)
    with pytest.raises(marker.MarkerError, match="AccessDenied"):
        marker.acquire(s3, BUCKET)
