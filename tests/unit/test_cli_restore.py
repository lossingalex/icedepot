# SPDX-License-Identifier: Apache-2.0
"""`icedepot restore`: specs/restore-requests. moto and temporary folders only."""

from __future__ import annotations

import json
from collections.abc import Iterator

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, media, restore, status
from tests import browse_fixtures as bf
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, make_bucket

runner = CliRunner()
KEYS = ("data/trip/a.jpg", "data/trip/day 2/b.jpg", "data/trip/day 2/c.mov")


@pytest.fixture(autouse=True)
def archived() -> None:
    with catalog.open_catalog() as cat:
        cat.start_batch("b1", "Pictures", "trip", bucket=BUCKET)
        bf.add(
            cat,
            "a.jpg",
            collection="trip",
            bucket=BUCKET,
            size=100,
            captured_at="2019-07-02T10:00:00",
            kind=media.PHOTO,
        )
        bf.add(
            cat,
            "day 2/b.jpg",
            collection="trip",
            bucket=BUCKET,
            size=200,
            captured_at="2019-07-03T10:00:00",
            kind=media.PHOTO,
        )
        bf.add(
            cat,
            "day 2/c.mov",
            collection="trip",
            bucket=BUCKET,
            size=300,
            captured_at="2019-08-01T10:00:00",
            kind=media.VIDEO,
        )


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        s3 = boto_session.client("s3")
        make_bucket(s3)
        for key in KEYS:
            s3.put_object(Bucket=BUCKET, Key=key, Body=b"x", StorageClass="DEEP_ARCHIVE")
        yield boto_session


def ready(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok())
    monkeypatch.setattr(status, "overview", lambda: overview)


def run(*args: str, given: str | None = None) -> tuple[int, str]:
    result = runner.invoke(cli.app, ["restore", *args], input=given)
    return result.exit_code, result.output


def test_fill_show_remove_and_clear_without_aws() -> None:
    code, out = run("add", "--folder", "trip/day 2")
    assert code == 0, out
    assert "2 files added to the restore basket." in out
    code, out = run("add", "data/trip/a.jpg", "data/trip/none.jpg")
    assert code == 0, out
    assert "Not archived in" in out and "data/trip/none.jpg" in out
    code, out = run("show")
    assert code == 0, out
    assert "3 files" in out
    assert "Bulk tier" in out
    assert "Files should be ready within 48 hours" in out
    assert "rates of us-east-1" in out
    code, out = run("show", "--tier", "standard", "--days", "3")
    assert "Standard tier" in out and "12 hours" in out
    code, out = run("remove", "data/trip/a.jpg")
    assert "1 file taken out" in out
    code, out = run("clear")
    assert "2 files taken out" in out
    code, out = run("show")
    assert "The restore basket is empty" in out


def test_add_by_month_and_search() -> None:
    code, out = run("add", "--month", "2019-07")
    assert code == 0 and "2 files added" in out
    code, out = run("add", "--search", "", "--type", "video")
    assert code == 0 and "1 file added" in out
    code, out = run("add", "--month", "2019-13")
    assert code == 1
    code, out = run("add", "--folder", "nothing")
    assert code == 1 and "No archived file found" in out


def test_add_needs_exactly_one_choice() -> None:
    code, out = run("add")
    assert code == 1 and "Give keys" in out
    code, out = run("add", "data/trip/a.jpg", "--month", "2019-07")
    assert code == 1


def test_bad_days_are_refused() -> None:
    code, out = run("show", "--days", "40")
    assert code == 1 and "1 to 30 days" in out


def test_request_asks_first(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    ready(monkeypatch, session)
    run("add", "--folder", "trip")
    code, out = run("request", given="n\n")
    assert code == 1
    assert "It costs money" in out
    assert "Nothing was requested." in out
    with restore.open_store() as store:
        assert store.requested() == []
    keys = [o["Key"] for o in session.client("s3").list_objects_v2(Bucket=BUCKET)["Contents"]]
    assert not any(key.startswith("_restores/") for key in keys)


def test_request_then_status(monkeypatch: pytest.MonkeyPatch, session: boto3.Session) -> None:
    ready(monkeypatch, session)
    run("add", "--folder", "trip")
    code, out = run("request", "--yes", "--days", "2")
    assert code == 0, out
    assert "Restore request for 3 files" in out
    with restore.open_store() as store:
        (basket,) = store.requested()
    assert f"Basket file: _restores/{basket.id}.json" in out
    body = session.client("s3").get_object(Bucket=BUCKET, Key=basket.basket_key)["Body"].read()
    assert json.loads(body)["keys"] == sorted(KEYS, key=str.lower)
    code, out = run("status")
    assert code == 0, out
    assert f"Basket {basket.id}: ready." in out
    code, out = run("status", basket.id)
    assert "data/trip/a.jpg" in out and "copy until" in out
    code, out = run("list")
    assert basket.id in out
    code, out = run("request", "--yes", "--basket", basket.id)
    assert code == 0 and "requested already" in out
    code, out = run("request", "--yes")
    assert code == 1 and "empty" in out


def test_status_offline_and_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    code, out = run("status", "--offline")
    assert code == 0 and "No restore requested yet." in out
    code, out = run("status", "20261201T100000Z-abcdef", "--offline")
    assert code == 1 and "no requested restore basket" in out


def test_request_needs_sign_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(auth.SignIn.NOT_SIGNED_IN))
    run("add", "--folder", "trip")
    code, out = run("request", "--yes")
    assert code == 1
    assert "Nothing was changed." in out
    code, out = run("status")
    assert code == 1


def test_files_deleted_from_the_archive_leave_the_basket(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    run("add", "--folder", "trip")

    def forget(key: str) -> None:
        with catalog.open_catalog() as cat:
            found = cat.object_by_key(key, BUCKET)
            assert found is not None
            cat.remove_objects([found.id])

    said = "1 file was taken out of the restore basket: it is not in the archive any more."
    forget(KEYS[0])
    code, out = run("show")
    assert code == 0 and said in out and "2 files" in out
    forget(KEYS[1])
    code, out = run("request", "--yes")
    assert code == 0 and said in out and "1 file requested" in out


def test_request_says_when_the_email_may_not_come(
    monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    request = {"Days": 1, "GlacierJobParameters": {"Tier": "Bulk"}}
    session.client("s3").restore_object(Bucket=BUCKET, Key=KEYS[0], RestoreRequest=request)
    monkeypatch.setattr(restore, "_mark_ready", lambda *args: False)
    run("add", "--folder", "trip")
    code, out = run("request", "--yes")
    assert code == 0, out
    assert "could not tell the restore email about 1 file already restored" in out
