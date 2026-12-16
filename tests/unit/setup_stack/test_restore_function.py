# SPDX-License-Identifier: Apache-2.0
"""The restore-email function inside the template, run against moto."""

from __future__ import annotations

import json
import types
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path
from typing import Any

import boto3
import pytest
from cfnlint.decode import decode
from moto import mock_aws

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


def put_basket(s3: Any, basket: str, keys: list[str]) -> None:
    body = json.dumps({"basket": basket, "keys": keys}).encode()
    s3.put_object(Bucket=BUCKET, Key=f"_restores/{basket}.json", Body=body)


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
    put_basket(aws["s3"], "basket-1", keys)

    restore(aws["s3"], keys[0])
    assert function.handler(event(keys[0])) == {"sent": []}  # b.heic not restored yet

    restore(aws["s3"], keys[1])
    assert function.handler(event(keys[1])) == {"sent": ["basket-1"]}
    [message] = emails(aws)
    assert "All 2 files of restore basket basket-1 are ready" in message


def test_never_two_emails_for_one_basket(aws: dict[str, Any], function: types.ModuleType) -> None:
    keys = ["data/one.jpg", "data/two.jpg"]
    for key in keys:
        put_archived(aws["s3"], key)
        restore(aws["s3"], key)
    put_basket(aws["s3"], "basket-2", keys)
    assert function.handler(event(*keys)) == {"sent": ["basket-2"]}
    assert function.handler(event(keys[0])) == {"sent": []}
    assert len(emails(aws)) == 1


def test_file_in_no_basket(aws: dict[str, Any], function: types.ModuleType) -> None:
    put_archived(aws["s3"], "data/lonely.jpg")
    restore(aws["s3"], "data/lonely.jpg")
    assert function.handler(event("data/lonely.jpg")) == {"sent": []}
    assert emails(aws) == []


def test_sent_basket_is_skipped_before_any_head(
    aws: dict[str, Any], function: types.ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = [f"data/many/{n}.jpg" for n in range(5)]
    for key in keys:
        put_archived(aws["s3"], key)
        restore(aws["s3"], key)
    put_basket(aws["s3"], "basket-3", keys)
    assert function.handler(event(keys[0])) == {"sent": ["basket-3"]}

    heads: list[str] = []
    original = function.s3.head_object
    monkeypatch.setattr(
        function.s3, "head_object", lambda **kw: heads.append(kw["Key"]) or original(**kw)
    )
    assert function.handler(event(*keys)) == {"sent": []}
    assert heads == []
