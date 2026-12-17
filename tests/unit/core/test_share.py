# SPDX-License-Identifier: Apache-2.0
"""Share links: specs/share-links. moto and temporary folders only, no real AWS."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import boto3
import pytest
import requests
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import auth, catalog, config, media, share, storage

ACCOUNT = "123456789012"
REGION = "eu-west-3"
BUCKET = f"icedepot-{ACCOUNT}-{REGION}"
SHA = "ab" * 32
KEY = "data/trips/Koh Samui/IMG_1.jpg"
BODY = b"original photo bytes"


@pytest.fixture
def connection() -> Iterator[auth.Connection]:
    with mock_aws():
        found = auth.connect(settings=config.Settings(region=REGION))
        assert found.state is auth.SignIn.READY
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION})
        yield found


@pytest.fixture
def s3(connection: auth.Connection) -> Any:
    return boto3.client("s3", region_name=REGION)


@pytest.fixture
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "app") as opened:
        yield opened


def record(
    cat: catalog.Catalog,
    *,
    key: str = KEY,
    bucket: str = BUCKET,
    kind: str = media.PHOTO,
    variants: tuple[str, ...] = (media.GRID, media.PREVIEW),
    status: str = catalog.STATUS_VERIFIED,
) -> int:
    collection, rel_path = key.removeprefix("data/").split("/", 1)
    found = cat.add_object(
        bucket=bucket,
        key=key,
        collection=collection,
        rel_path=rel_path,
        size=len(BODY),
        sha256=SHA,
        mtime_ns=0,
        status=status,
    )
    cat.set_media(found.id, media.Media(kind=kind))
    for variant in variants:
        cat.add_thumb(found.id, variant, storage.thumbnail_key(SHA, variant), 10)
    return found.id


def put_original(s3: Any, *, storage_class: str = "DEEP_ARCHIVE", key: str = KEY) -> None:
    s3.put_object(Bucket=BUCKET, Key=key, Body=BODY, StorageClass=storage_class)


def put_preview(s3: Any, variant: str = media.PREVIEW) -> None:
    s3.put_object(Bucket=BUCKET, Key=storage.thumbnail_key(SHA, variant), Body=b"webp")


def query(url: str) -> dict[str, str]:
    return {name: values[0] for name, values in parse_qs(urlparse(url).query).items()}


def test_restored_original(s3: Any, connection: auth.Connection, cat: catalog.Catalog) -> None:
    record(cat)
    put_original(s3)
    s3.restore_object(Bucket=BUCKET, Key=KEY, RestoreRequest={"Days": 3})
    link = share.make_link(cat, connection, KEY, hours=6)
    assert link.is_original
    assert link.name == "IMG_1.jpg"
    assert link.asked_hours == 6
    assert link.shortened_by is None
    now = datetime.now(UTC)
    assert now + timedelta(hours=5, minutes=55) < link.expires_at <= now + timedelta(hours=6)
    parsed = urlparse(link.url)
    assert parsed.scheme == "https"
    assert parsed.hostname == f"{BUCKET}.s3.{REGION}.amazonaws.com"
    assert unquote(parsed.path) == "/" + KEY
    params = query(link.url)
    assert params["X-Amz-Algorithm"] == "AWS4-HMAC-SHA256"
    assert 5 * 3600 < int(params["X-Amz-Expires"]) <= 6 * 3600
    assert params["response-content-disposition"].startswith('attachment; filename="IMG_1.jpg"')
    assert requests.get(link.url, timeout=10).content == BODY


def test_link_session_reads_one_object(s3: Any, connection: auth.Connection) -> None:
    calls: list[dict[str, Any]] = []
    real = connection.sign_in_client("sts")

    class Recording:
        def assume_role(self, **kwargs: Any) -> Any:
            calls.append(kwargs)
            return real.assume_role(**kwargs)

    fake = dataclasses.replace(connection)
    object.__setattr__(fake, "sign_in_client", lambda service: Recording())
    session, ends, shortened = share.link_session(fake, BUCKET, KEY, 7200)
    assert not shortened
    [call] = calls
    assert call["RoleArn"] == f"arn:aws:iam::{ACCOUNT}:role/IceDepotUser"
    assert call["DurationSeconds"] == 7200
    assert call["RoleSessionName"] == "icedepot-share"
    policy = json.loads(call["Policy"])
    [statement] = policy["Statement"]
    assert statement == {
        "Effect": "Allow",
        "Action": "s3:GetObject",
        "Resource": f"arn:aws:s3:::{BUCKET}/{KEY}",
        "Condition": {"StringEquals": {"aws:ResourceAccount": ACCOUNT}},
    }
    assert session.get_credentials().access_key != "testing"
    assert ends > datetime.now(UTC) + timedelta(minutes=110)


class OneHourRole:
    """An STS that refuses sessions over one hour, as a role made before this change."""

    def __init__(self, real: Any) -> None:
        self.real = real
        self.asked: list[int] = []

    def assume_role(self, **kwargs: Any) -> Any:
        self.asked.append(kwargs["DurationSeconds"])
        if kwargs["DurationSeconds"] > 3600:
            raise ClientError(
                {"Error": {"Code": "ValidationError", "Message": "exceeds MaxSessionDuration"}},
                "AssumeRole",
            )
        return self.real.assume_role(**kwargs)


def test_one_hour_role_gives_a_one_hour_link(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog
) -> None:
    record(cat)
    put_preview(s3)
    sts = OneHourRole(connection.sign_in_client("sts"))
    fake = dataclasses.replace(connection)
    object.__setattr__(fake, "sign_in_client", lambda service: sts)
    link = share.make_link(cat, fake, KEY, hours=12, preview=True)
    assert sts.asked == [43200, 3600]
    assert link.shortened_by == "role"
    assert link.expires_at <= datetime.now(UTC) + timedelta(hours=1)
    assert int(query(link.url)["X-Amz-Expires"]) <= 3600
    assert "1 hour" in (share.shortened_text(link) or "")


def test_other_refusal_is_not_retried(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog
) -> None:
    record(cat)
    put_preview(s3)

    class Denied:
        def assume_role(self, **kwargs: Any) -> Any:
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "AssumeRole")

    fake = dataclasses.replace(connection)
    object.__setattr__(fake, "sign_in_client", lambda service: Denied())
    with pytest.raises(share.Refused, match="AccessDenied"):
        share.make_link(cat, fake, KEY, preview=True)


def test_restored_copy_ends_first(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    record(cat)
    put_original(s3)
    soon = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=2)
    head = {"StorageClass": "DEEP_ARCHIVE", "Restore": restore_header(soon)}
    monkeypatch.setattr(share, "_head", lambda client, bucket, key: head)
    link = share.make_link(cat, connection, KEY, hours=12)
    assert link.expires_at == soon
    assert link.shortened_by == "restore"
    assert "restored copy" in (share.shortened_text(link) or "")
    assert int(query(link.url)["X-Amz-Expires"]) <= 2 * 3600


def test_restored_copy_ending_too_soon(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    record(cat)
    put_original(s3)
    soon = datetime.now(UTC) + timedelta(minutes=2)
    head = {"StorageClass": "DEEP_ARCHIVE", "Restore": restore_header(soon)}
    monkeypatch.setattr(share, "_head", lambda client, bucket, key: head)
    with pytest.raises(share.NotRestored, match="under 5 minutes"):
        share.make_link(cat, connection, KEY)


def restore_header(expires: datetime) -> str:
    text = expires.strftime("%a, %d %b %Y %H:%M:%S GMT")
    return f'ongoing-request="false", expiry-date="{text}"'


def test_original_still_in_deep_archive(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog
) -> None:
    record(cat)
    put_original(s3)
    with pytest.raises(share.NotRestored, match="Restore it first"):
        share.make_link(cat, connection, KEY)


def test_original_still_restoring() -> None:
    with pytest.raises(share.StillRestoring, match="still being restored"):
        share.restored_until({"Restore": 'ongoing-request="true"'})


def test_restore_header_reading() -> None:
    assert share.restored_until({}) is None
    ends = datetime(2026, 12, 21, 0, 0, tzinfo=UTC)
    assert share.restored_until({"Restore": restore_header(ends)}) == ends
    assert share.restored_until({"Restore": 'ongoing-request="false"'}) is None
    assert share.restored_until({"Restore": 'ongoing-request="false", expiry-date="x"'}) is None


def test_original_in_standard_storage(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog
) -> None:
    record(cat)
    put_original(s3, storage_class="STANDARD")
    link = share.make_link(cat, connection, KEY, hours=1)
    assert link.shortened_by is None
    assert requests.get(link.url, timeout=10).content == BODY


def test_preview_of_a_photo(s3: Any, connection: auth.Connection, cat: catalog.Catalog) -> None:
    record(cat)
    put_preview(s3)
    link = share.make_link(cat, connection, KEY, preview=True)
    assert link.what == media.PREVIEW
    assert link.name == "IMG_1 (p1600).webp"
    assert unquote(urlparse(link.url).path) == "/" + storage.thumbnail_key(SHA, media.PREVIEW)
    assert query(link.url)["response-content-disposition"].startswith("inline;")
    assert requests.get(link.url, timeout=10).content == b"webp"


def test_preview_of_a_video_is_its_clip(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog
) -> None:
    key = "data/trips/clip.mov"
    record(cat, key=key, kind=media.VIDEO, variants=(media.GRID, media.POSTER, media.CLIP))
    put_preview(s3, media.CLIP)
    link = share.make_link(cat, connection, key, preview=True)
    assert link.what == media.CLIP
    assert link.name == "clip (clip480).mp4"


def test_preview_missing_from_the_bucket(
    s3: Any, connection: auth.Connection, cat: catalog.Catalog
) -> None:
    record(cat)
    with pytest.raises(share.NotArchived, match="not in the bucket"):
        share.make_link(cat, connection, KEY, preview=True)


def test_no_preview(s3: Any, connection: auth.Connection, cat: catalog.Catalog) -> None:
    record(cat, variants=())
    with pytest.raises(share.NoPreview):
        share.make_link(cat, connection, KEY, preview=True)


def test_unexpected_preview_key(s3: Any, connection: auth.Connection, cat: catalog.Catalog) -> None:
    found = record(cat, variants=())
    cat.add_thumb(found, media.PREVIEW, "_thumbs/elsewhere.webp", 10)
    with pytest.raises(share.NoPreview, match="unexpected key"):
        share.make_link(cat, connection, KEY, preview=True)


def test_not_archived(s3: Any, connection: auth.Connection, cat: catalog.Catalog) -> None:
    with pytest.raises(share.NotArchived):
        share.make_link(cat, connection, KEY)
    record(cat, status="uploading")
    with pytest.raises(share.NotArchived):
        share.make_link(cat, connection, KEY)


def test_other_bucket(s3: Any, connection: auth.Connection, cat: catalog.Catalog) -> None:
    record(cat, bucket=f"icedepot-{ACCOUNT}-us-east-1")
    with pytest.raises(share.NotArchived, match=BUCKET):
        share.make_link(cat, connection, KEY)


@pytest.mark.parametrize("hours", [0, 13, -1])
def test_hours_out_of_range(hours: int, cat: catalog.Catalog) -> None:
    with pytest.raises(share.ShareError, match="1 to 12 hours"):
        share.make_link(cat, auth.Connection(auth.SignIn.READY, REGION), KEY, hours=hours)


def test_not_signed_in(cat: catalog.Catalog) -> None:
    with pytest.raises(share.NotSignedIn):
        share.make_link(cat, auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION), KEY)
    identity = auth.Identity(ACCOUNT, f"arn:aws:iam::{ACCOUNT}:user/icedepot")
    with pytest.raises(share.NotSignedIn):
        share.link_session(auth.Connection(auth.SignIn.READY, REGION, identity), BUCKET, KEY, 60)


def test_content_disposition_keeps_non_ascii_names() -> None:
    value = share.content_disposition('Été "à" Nice.jpg', attachment=True)
    assert value == (
        'attachment; filename="_t_ ___ Nice.jpg"; '
        "filename*=UTF-8''%C3%89t%C3%A9%20%22%C3%A0%22%20Nice.jpg"
    )
    assert share.content_disposition("a.webp", attachment=False).startswith('inline; filename="a')


def test_link_is_not_in_repr(s3: Any, connection: auth.Connection, cat: catalog.Catalog) -> None:
    record(cat)
    put_preview(s3)
    link = share.make_link(cat, connection, KEY, preview=True)
    assert "X-Amz" not in repr(link)
    assert link.url not in repr(link)


def test_restore_header_without_a_zone_is_utc() -> None:
    found = share.restored_until({"Restore": 'ongoing-request="false", expiry-date="21 Dec 2026"'})
    assert found is None or found.tzinfo is not None
    header = 'ongoing-request="false", expiry-date="Mon, 21 Dec 2026 00:00:00 -0000"'
    assert share.restored_until({"Restore": header}) == datetime(2026, 12, 21, tzinfo=UTC)
