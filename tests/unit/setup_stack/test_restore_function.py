# SPDX-License-Identifier: Apache-2.0
"""The restore-email function inside the template, run against moto."""

from __future__ import annotations

import hashlib
import json
import types
from collections.abc import Iterator
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import boto3
import pytest
from botocore.exceptions import ClientError
from cfnlint.decode import decode
from moto import mock_aws

from icedepot.core import catalog
from icedepot.core import restore as core_restore

TEMPLATE = Path(str(files("icedepot") / "aws" / "icedepot-setup.yaml"))
BUCKET = "icedepot-123456789012-us-east-1"


def load_function() -> types.ModuleType:
    decoded, _ = decode(str(TEMPLATE))
    source = decoded["Resources"]["RestoreFunction"]["Properties"]["Code"]["ZipFile"]
    module = types.ModuleType("index")
    exec(compile(str(source), "index.py", "exec"), module.__dict__)  # noqa: S102 (our own template)
    return module


@pytest.fixture
def aws() -> Iterator[dict[str, Any]]:
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket=BUCKET)
        sns = boto3.client("sns", region_name="us-east-1")
        topic = sns.create_topic(Name="icedepot")["TopicArn"]
        sqs = boto3.client("sqs", region_name="us-east-1")
        queue = sqs.create_queue(QueueName="inbox")["QueueUrl"]
        queue_arn = sqs.get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])
        sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=queue_arn["Attributes"]["QueueArn"])
        yield {"s3": s3, "topic": topic, "sqs": sqs, "queue": queue}


def put_archived(s3: Any, key: str) -> None:
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"x", StorageClass="DEEP_ARCHIVE")


def put_basket(s3: Any, basket: str, keys: list[str], **more: Any) -> None:
    body = json.dumps({"basket": basket, "keys": keys, **more}).encode()
    s3.put_object(Bucket=BUCKET, Key=f"_restores/{basket}.json", Body=body)


def marker_key(basket: str, key: str) -> str:
    return f"_restores/{basket}/ready/{hashlib.sha256(key.encode()).hexdigest()}"


def names(s3: Any, prefix: str) -> list[str]:
    listed = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix)
    return [item["Key"] for item in listed.get("Contents", [])]


def event(*keys: str) -> dict[str, Any]:
    return {
        "Records": [
            {"s3": {"bucket": {"name": BUCKET}, "object": {"key": k.replace(" ", "+")}}}
            for k in keys
        ]
    }


def emails(aws: dict[str, Any]) -> list[str]:
    messages = aws["sqs"].receive_message(QueueUrl=aws["queue"], MaxNumberOfMessages=10)
    return [json.loads(m["Body"])["Message"] for m in messages.get("Messages", [])]


def subjects(aws: dict[str, Any]) -> list[str]:
    messages = aws["sqs"].receive_message(QueueUrl=aws["queue"], MaxNumberOfMessages=10)
    return [json.loads(m["Body"])["Subject"] for m in messages.get("Messages", [])]


def restore(s3: Any, key: str) -> None:
    s3.restore_object(
        Bucket=BUCKET, Key=key, RestoreRequest={"Days": 1, "GlacierJobParameters": {"Tier": "Bulk"}}
    )


@pytest.fixture
def function(monkeypatch: pytest.MonkeyPatch, aws: dict[str, Any]) -> types.ModuleType:
    monkeypatch.setenv("TOPIC_ARN", aws["topic"])
    return load_function()


def test_one_email_when_the_whole_basket_is_ready(
    aws: dict[str, Any], function: types.ModuleType
) -> None:
    keys = ["data/photos/Koh Samui/a.heic", "data/photos/b.heic"]
    for key in keys:
        put_archived(aws["s3"], key)
    put_basket(aws["s3"], "basket-1", keys, days=7, bytes=3_400_000_000, files=2)

    restore(aws["s3"], keys[0])
    assert function.handler(event(keys[0])) == {"sent": []}  # b.heic not restored yet
    assert names(aws["s3"], "_restores/basket-1/ready/") == [marker_key("basket-1", keys[0])]

    restore(aws["s3"], keys[1])
    assert function.handler(event(keys[1])) == {"sent": ["basket-1"]}
    [message] = emails(aws)
    assert message.startswith(
        "All 2 files of restore basket basket-1 are ready to download (3.4 GB)."
    )
    assert "AWS keeps the restored copies for 7 days: download them before about " in message
    assert "Open IceDepot and go to Restore to download them." in message
    assert "Files: photos/Koh Samui/a.heic, photos/b.heic." in message
    assert "_restores/basket-1.sent" in names(aws["s3"], "_restores/basket-1.sent")


def test_subject(aws: dict[str, Any], function: types.ModuleType) -> None:
    put_basket(aws["s3"], "b", ["data/x.jpg"])
    function.handler(event("data/x.jpg"))
    assert subjects(aws) == ["IceDepot: your restored files are ready"]


def test_expiry_date_is_estimated_from_the_first_ready_file(function: types.ModuleType) -> None:
    first = datetime(2026, 12, 17, 15, 30, tzinfo=UTC)
    text = function.summary({"basket": "b", "days": 7}, ["data/c/a.jpg"], first)
    # S3 keeps a copy for the days asked, counted from the restore and rounded up to midnight UTC.
    assert "download them before about 2026-12-25 (UTC)." in text


def test_summary_without_days_or_size(function: types.ModuleType) -> None:
    text = function.summary({"basket": "b"}, ["data/c/a.jpg"], datetime(2026, 1, 1, tzinfo=UTC))
    assert text.startswith("All 1 files of restore basket b are ready to download.")
    assert "AWS keeps" not in text


def test_summary_lists_five_names_at_most(function: types.ModuleType) -> None:
    keys = [f"data/c/{n}.jpg" for n in range(8)]
    text = function.summary({"basket": "b"}, keys, datetime(2026, 1, 1, tzinfo=UTC))
    assert "Files: c/0.jpg, c/1.jpg, c/2.jpg, c/3.jpg, c/4.jpg and 3 more." in text


@pytest.mark.parametrize(
    ("size", "text"),
    [
        (0, "0 bytes"),
        (999, "999 bytes"),
        (1500, "1.5 KB"),
        (2_000_000, "2.0 MB"),
        (3 * 10**12, "3.0 TB"),
    ],
)
def test_size_text(function: types.ModuleType, size: int, text: str) -> None:
    assert function.size(size) == text


def test_never_two_emails_for_one_basket(aws: dict[str, Any], function: types.ModuleType) -> None:
    keys = ["data/one.jpg", "data/two.jpg"]
    for key in keys:
        put_archived(aws["s3"], key)
        restore(aws["s3"], key)
    put_basket(aws["s3"], "basket-2", keys)
    assert function.handler(event(*keys)) == {"sent": ["basket-2"]}
    assert function.handler(event(keys[0])) == {"sent": []}
    assert len(emails(aws)) == 1


def test_two_runs_that_both_see_every_marker_send_one_email(
    aws: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two events at once: both functions find every marker, only one writes the .sent file."""
    monkeypatch.setenv("TOPIC_ARN", aws["topic"])
    first, second = load_function(), load_function()
    keys = ["data/one.jpg", "data/two.jpg"]
    put_basket(aws["s3"], "both", keys)
    for key in keys:
        aws["s3"].put_object(Bucket=BUCKET, Key=marker_key("both", key), Body=b"")
    # The second run listed the baskets before the first one wrote the .sent file.
    baskets = list(second._baskets(BUCKET))
    assert first.handler(event(keys[0])) == {"sent": ["both"]}
    monkeypatch.setattr(second, "_baskets", lambda bucket: iter(baskets))
    assert second.handler(event(keys[1])) == {"sent": []}
    assert len(emails(aws)) == 1


def test_file_in_no_basket(aws: dict[str, Any], function: types.ModuleType) -> None:
    put_archived(aws["s3"], "data/lonely.jpg")
    restore(aws["s3"], "data/lonely.jpg")
    put_basket(aws["s3"], "other", ["data/other.jpg"])
    assert function.handler(event("data/lonely.jpg")) == {"sent": []}
    assert emails(aws) == []
    assert names(aws["s3"], "_restores/other/") == []


def test_files_ready_when_asked_count(aws: dict[str, Any], function: types.ModuleType) -> None:
    """IceDepot marks files already restored when asked: S3 sends no event for them."""
    keys = ["data/c/old.jpg", "data/c/new.jpg"]
    put_basket(aws["s3"], "mixed", keys)
    aws["s3"].put_object(Bucket=BUCKET, Key=marker_key("mixed", keys[0]), Body=b"")
    assert function.handler(event(keys[1])) == {"sent": ["mixed"]}


def test_a_file_in_two_baskets(aws: dict[str, Any], function: types.ModuleType) -> None:
    put_basket(aws["s3"], "first", ["data/c/shared.jpg"])
    put_basket(aws["s3"], "second", ["data/c/shared.jpg", "data/c/later.jpg"])
    assert function.handler(event("data/c/shared.jpg")) == {"sent": ["first"]}
    assert function.handler(event("data/c/later.jpg")) == {"sent": ["second"]}
    assert len(emails(aws)) == 2


def test_keys_with_spaces_and_accents(aws: dict[str, Any], function: types.ModuleType) -> None:
    key = "data/photos/Été 2026/plage à midi.jpg"
    put_basket(aws["s3"], "accents", [key])
    record = {"s3": {"bucket": {"name": BUCKET}, "object": {"key": quote_plus(key)}}}
    assert function.handler({"Records": [record]}) == {"sent": ["accents"]}
    assert names(aws["s3"], "_restores/accents/ready/") == [marker_key("accents", key)]


def test_a_key_twice_in_the_basket_file_counts_once(
    aws: dict[str, Any], function: types.ModuleType
) -> None:
    put_basket(aws["s3"], "twice", ["data/a.jpg", "data/a.jpg"])
    assert function.handler(event("data/a.jpg")) == {"sent": ["twice"]}
    assert emails(aws)[0].startswith("All 1 files")


def test_never_reads_archived_files(
    aws: dict[str, Any], function: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(**_: Any) -> None:
        raise AssertionError("the function must not read data/")

    monkeypatch.setattr(function.s3, "head_object", refuse)
    keys = ["data/one.jpg", "data/two.jpg"]
    put_basket(aws["s3"], "nohead", keys)
    assert function.handler(event(*keys)) == {"sent": ["nohead"]}


def test_sent_basket_is_skipped_before_reading_it(
    aws: dict[str, Any], function: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = [f"data/many/{n}.jpg" for n in range(5)]
    put_basket(aws["s3"], "basket-3", keys)
    assert function.handler(event(*keys)) == {"sent": ["basket-3"]}

    calls: list[str] = []
    original = function.s3.get_object
    monkeypatch.setattr(
        function.s3, "get_object", lambda **kw: calls.append(kw["Key"]) or original(**kw)
    )
    function.BASKETS.clear()
    assert function.handler(event(*keys)) == {"sent": []}
    assert calls == []


def test_basket_files_are_read_once(
    aws: dict[str, Any], function: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = [f"data/many/{n}.jpg" for n in range(3)]
    put_basket(aws["s3"], "once", keys)
    calls: list[str] = []
    original = function.s3.get_object
    monkeypatch.setattr(
        function.s3, "get_object", lambda **kw: calls.append(kw["Key"]) or original(**kw)
    )
    for key in keys:
        function.handler(event(key))
    assert calls == ["_restores/once.json"]


def test_more_than_a_thousand_files(aws: dict[str, Any], function: types.ModuleType) -> None:
    keys = [f"data/big/{n}.jpg" for n in range(1001)]
    put_basket(aws["s3"], "big", keys)
    for key in keys[:-1]:
        aws["s3"].put_object(Bucket=BUCKET, Key=marker_key("big", key), Body=b"")
    assert function.handler(event(keys[-1])) == {"sent": ["big"]}
    assert "and 996 more." in emails(aws)[0]


def test_inline_code_fits_in_the_template() -> None:
    decoded, _ = decode(str(TEMPLATE))
    source = str(decoded["Resources"]["RestoreFunction"]["Properties"]["Code"]["ZipFile"])
    assert len(source) <= 4096  # CloudFormation's limit for inline code


def test_a_file_that_was_refused_does_not_hold_the_email_back_and_gets_its_own(
    aws: dict[str, Any], function: types.ModuleType
) -> None:
    """IceDepot's own request, with this function: specs/restore-requests."""
    keys = [f"data/trip/{name}" for name in ("a.jpg", "b.jpg", "c.mov")]
    with catalog.open_catalog() as cat, core_restore.open_store() as store:
        for number, key in enumerate(keys):
            put_archived(aws["s3"], key)
            cat.add_object(
                bucket=BUCKET,
                key=key,
                collection="trip",
                rel_path=key.removeprefix("data/trip/"),
                size=3,
                sha256=f"{number:064x}",
                mtime_ns=1,
                status=catalog.STATUS_VERIFIED,
            )
        store.add(cat, BUCKET, [obj.id for obj in cat.all_objects()])

        class Refuses:
            """S3, too busy for one file."""

            def __getattr__(self, name: str) -> Any:
                return getattr(aws["s3"], name)

            def restore_object(self, **kwargs: Any) -> Any:
                if kwargs["Key"] == keys[2]:
                    raise ClientError({"Error": {"Code": "SlowDown"}}, "RestoreObject")
                return aws["s3"].restore_object(**kwargs)

        first = core_restore.request(store, Refuses(), BUCKET)
        assert (first.requested, first.failed, first.unmarked) == (2, 1, 0)
        for key in keys[:2]:
            function.handler(event(key))
        assert len(emails(aws)) == 1
        again = core_restore.request(store, Refuses(), BUCKET, first.basket.id)
        assert again.failed == 1
        function.handler(event(keys[0]))
        assert emails(aws) == []  # nothing new is on its way
        assert core_restore.request(store, aws["s3"], BUCKET, first.basket.id).requested == 1
        function.handler(event(keys[0]))
        assert emails(aws) == []
        function.handler(event(keys[2]))
        assert len(emails(aws)) == 1
