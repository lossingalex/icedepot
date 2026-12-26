# SPDX-License-Identifier: Apache-2.0
"""Bucket health check against moto: specs/bucket-health."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from typing import Any

import boto3
import pytest
from botocore.compat import XMLParseError
from botocore.exceptions import BotoCoreError, ClientError
from botocore.parsers import ResponseParserError
from botocore.stub import Stubber
from moto import mock_aws

from icedepot.core import health
from icedepot.core.health import Status
from tests.bucket_policy import template_policy

ACCOUNT = "123456789012"
REGION = "eu-west-3"
BUCKET = "icedepot-123456789012-eu-west-3"


def make_healthy(s3: Any, bucket: str = BUCKET, region: str = REGION) -> None:
    """A bucket set up exactly as the setup stack does it."""
    s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": region})
    s3.put_public_access_block(
        Bucket=bucket,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )
    s3.put_bucket_encryption(
        Bucket=bucket,
        ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]
        },
    )
    s3.put_bucket_ownership_controls(
        Bucket=bucket, OwnershipControls={"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]}
    )
    s3.put_bucket_versioning(Bucket=bucket, VersioningConfiguration={"Status": "Enabled"})
    s3.put_bucket_lifecycle_configuration(
        Bucket=bucket,
        LifecycleConfiguration={
            "Rules": [
                {
                    "ID": rule_id,
                    "Status": "Enabled",
                    "Filter": {"Prefix": ""},
                    "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
                }
                for rule_id in sorted(health.LIFECYCLE_RULE_IDS)
            ]
        },
    )
    # Note: moto refuses every PutObject under data/ once this policy is on (it ignores the
    # conditions), so tests that upload never use this bucket.
    s3.put_bucket_policy(Bucket=bucket, Policy=json.dumps(template_policy(bucket)))
    function = make_function(region)
    s3.put_bucket_notification_configuration(
        Bucket=bucket,
        NotificationConfiguration={
            "LambdaFunctionConfigurations": [
                {"LambdaFunctionArn": function, "Events": ["s3:ObjectRestore:Completed"]}
            ]
        },
    )


def make_function(region: str) -> str:
    iam = boto3.client("iam", region_name=region)
    role = iam.create_role(
        RoleName="restore-email",
        AssumeRolePolicyDocument='{"Version":"2012-10-17","Statement":[]}',
    )["Role"]["Arn"]
    return str(
        boto3.client("lambda", region_name=region).create_function(
            FunctionName="restore-email",
            Runtime="python3.13",
            Role=role,
            Handler="index.handler",
            Code={"ZipFile": b"PK\x05\x06" + b"\x00" * 18},
        )["FunctionArn"]
    )


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        yield boto3.client("s3", region_name=REGION)


def by_id(results: list[health.Result]) -> dict[str, health.Result]:
    return {r.id: r for r in results}


def test_healthy_bucket(s3: Any) -> None:
    make_healthy(s3)
    results = health.check_bucket(s3, BUCKET, REGION, ACCOUNT)
    assert [r.id for r in results] == [
        "bucket",
        "public-access",
        "encryption",
        "ownership",
        "versioning",
        "lifecycle",
        "restore-email",
        "overwrite-protection",
    ]
    assert all(r.status is Status.OK for r in results), results
    assert all(r.advice == "" for r in results)
    assert not health.has_problem(results)


def test_missing_bucket(s3: Any) -> None:
    [result] = health.check_bucket(s3, BUCKET, REGION, ACCOUNT)
    assert result.status is Status.PROBLEM
    assert "Deploy the IceDepot setup stack in eu-west-3" in result.advice


def test_bucket_in_another_region(s3: Any) -> None:
    make_healthy(s3)
    [result] = health.check_bucket(s3, BUCKET, "us-east-1", ACCOUNT)
    assert result.status is Status.PROBLEM
    assert "icedepot setup aws --region eu-west-3" in result.advice


def test_archive_in_another_region(s3: Any) -> None:
    make_healthy(s3)  # the stack is in eu-west-3, the AWS settings name another region
    s3.create_bucket(
        Bucket="icedepot-123456789012-notes",
        CreateBucketConfiguration={"LocationConstraint": REGION},
    )
    here = "icedepot-123456789012-ap-southeast-2"
    [result] = health.check_bucket(s3, here, "ap-southeast-2", ACCOUNT)
    assert result.status is Status.PROBLEM
    assert result.advice == (
        "Your archive is in eu-west-3, but IceDepot looks in ap-southeast-2: the region saved "
        "in IceDepot or, when none is saved, the default region of your AWS settings. "
        "Run `icedepot setup aws --region eu-west-3`, then check again."
    )


def test_archives_in_two_other_regions(s3: Any) -> None:
    make_healthy(s3)
    boto3.client("s3", region_name="eu-west-1").create_bucket(
        Bucket="icedepot-123456789012-eu-west-1",
        CreateBucketConfiguration={"LocationConstraint": "eu-west-1"},
    )
    [result] = health.check_bucket(s3, "icedepot-123456789012-us-west-2", "us-west-2", ACCOUNT)
    assert "Your archive buckets are in eu-west-1 and eu-west-3" in result.advice
    assert "--region eu-west-1`" in result.advice


class DeniedHead:
    """S3 answering "access denied" to HeadBucket, with these buckets in the account."""

    def __init__(self, names: list[str] | None) -> None:
        self.names = names

    def head_bucket(self, **_: Any) -> None:
        raise ClientError({"Error": {"Code": "403"}}, "HeadBucket")

    def list_buckets(self) -> dict[str, Any]:
        if self.names is None:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "ListBuckets")
        return {"Buckets": [{"Name": name} for name in self.names]}

    def __getattr__(self, name: str) -> Any:
        def call(**_: Any) -> None:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, name)

        return call


@pytest.mark.parametrize(
    ("names", "status"),
    [
        (["icedepot-123456789012-eu-west-1"], Status.PROBLEM),
        (["icedepot-123456789012-eu-west-1", BUCKET], Status.WARNING),
        ([], Status.WARNING),
        (None, Status.WARNING),
    ],
)
def test_denied_bucket_with_an_archive_elsewhere(names: list[str] | None, status: Status) -> None:
    result = health.check_bucket(DeniedHead(names), BUCKET, REGION, ACCOUNT)[0]
    assert result.status is status


def test_public_access_opened(s3: Any) -> None:
    make_healthy(s3)
    s3.put_public_access_block(
        Bucket=BUCKET,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": False,
            "RestrictPublicBuckets": True,
        },
    )
    result = by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))["public-access"]
    assert result.status is Status.PROBLEM
    assert "Block Public Access" in result.advice
    assert health.has_problem([result])


def test_public_access_block_removed(s3: Any) -> None:
    make_healthy(s3)
    s3.delete_public_access_block(Bucket=BUCKET)
    assert (
        by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))["public-access"].status
        is Status.PROBLEM
    )


def test_encryption_removed(s3: Any) -> None:
    make_healthy(s3)
    s3.delete_bucket_encryption(Bucket=BUCKET)
    result = by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))["encryption"]
    # Newer S3 always encrypts; moto may still report a default. Either way never a crash.
    assert result.status in {Status.OK, Status.PROBLEM}


def test_ownership_not_enforced(s3: Any) -> None:
    make_healthy(s3)
    s3.delete_bucket_ownership_controls(Bucket=BUCKET)
    assert (
        by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))["ownership"].status
        is Status.WARNING
    )


def test_versioning_suspended(s3: Any) -> None:
    make_healthy(s3)
    s3.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Suspended"})
    assert (
        by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))["versioning"].status
        is Status.PROBLEM
    )


def test_lifecycle_rule_missing(s3: Any) -> None:
    make_healthy(s3)
    s3.delete_bucket_lifecycle(Bucket=BUCKET)
    result = by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))["lifecycle"]
    assert result.status is Status.WARNING
    assert "icedepot-noncurrent-data" in result.advice


def test_restore_notification_missing(s3: Any) -> None:
    make_healthy(s3)
    s3.put_bucket_notification_configuration(Bucket=BUCKET, NotificationConfiguration={})
    assert (
        by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))["restore-email"].status
        is Status.WARNING
    )


def test_no_bucket_policy_is_a_warning(s3: Any) -> None:
    make_healthy(s3)
    s3.delete_bucket_policy(Bucket=BUCKET)
    results = health.check_bucket(s3, BUCKET, REGION, ACCOUNT)
    result = by_id(results)["overwrite-protection"]
    assert result.status is Status.WARNING
    assert "no policy" in result.advice
    assert "Update the icedepot stack in CloudFormation with the latest template" in result.advice
    assert "check that your browser did not change the user name" in result.advice
    assert not health.has_problem(results)


@pytest.mark.parametrize(
    "statement",
    [
        {"Effect": "Allow", "Principal": "*", "Action": "s3:GetObject", "Resource": "x/data/*"},
        {
            "Effect": "Deny",
            "Principal": "*",
            "Action": "s3:PutObject",
            "Resource": f"arn:aws:s3:::{BUCKET}/_thumbs/*",
            "Condition": {"Null": {"s3:if-none-match": "true"}},
        },
        {
            "Effect": "Deny",
            "Principal": "*",
            "Action": "s3:DeleteObject",
            "Resource": f"arn:aws:s3:::{BUCKET}/data/*",
        },
        {
            "Effect": "Deny",
            "Principal": "*",
            "Action": "s3:PutObject",
            "Resource": f"arn:aws:s3:::{BUCKET}/data/*",
            "Condition": "not a map",
        },
    ],
)
def test_policy_without_the_statement_is_a_warning(s3: Any, statement: dict[str, Any]) -> None:
    make_healthy(s3)
    text = json.dumps({"Version": "2012-10-17", "Statement": [statement]})
    s3.delete_bucket_policy(Bucket=BUCKET)
    with Stubber(s3) as stub:
        stub.add_response(
            "get_bucket_policy",
            {"Policy": text},
            {"Bucket": BUCKET, "ExpectedBucketOwner": ACCOUNT},
        )
        result = health._overwrite_protection(health._OwnedBucket(s3, ACCOUNT), BUCKET)
    assert result.status is Status.WARNING
    assert "does not refuse replacing" in result.advice


def test_unreadable_policy_text_is_a_warning() -> None:
    s3 = boto3.client("s3", region_name=REGION)
    with Stubber(s3) as stub:
        stub.add_response("get_bucket_policy", {"Policy": "not json"}, {"Bucket": BUCKET})
        result = health._overwrite_protection(s3, BUCKET)
    assert result.status is Status.WARNING


def test_policy_read_error_is_a_warning() -> None:
    s3 = boto3.client("s3", region_name=REGION)
    with Stubber(s3) as stub:
        stub.add_client_error("get_bucket_policy", "SlowDown", http_status_code=503)
        result = health._guard(
            "overwrite-protection", "t", lambda: health._overwrite_protection(s3, BUCKET)
        )
    assert result.status is Status.WARNING
    assert "SlowDown" in result.advice


class Answers:
    """An S3 client with one answer for each call, whatever the order: the checks run at the same
    time. An answer is a response, or the code of an error."""

    def __init__(self, **answers: dict[str, Any] | str) -> None:
        self._answers = answers

    def __getattr__(self, name: str) -> Callable[..., dict[str, Any]]:
        answer = self._answers[name]

        def call(**arguments: Any) -> dict[str, Any]:
            if name != "list_buckets":  # the one call on no bucket
                assert arguments == {"Bucket": BUCKET, "ExpectedBucketOwner": ACCOUNT}
            if isinstance(answer, str):
                raise ClientError({"Error": {"Code": answer, "Message": "no"}}, name)
            return answer

        return call


DENIED = {
    "get_public_access_block": "AccessDenied",
    "get_bucket_encryption": "AccessDenied",
    "get_bucket_lifecycle_configuration": "AccessDenied",
    "get_bucket_notification_configuration": "AccessDenied",
    "get_bucket_policy": "AccessDenied",
}


def test_denied_check_is_a_warning_and_others_still_run() -> None:
    s3 = Answers(
        **DENIED,
        head_bucket={},
        get_bucket_location={"LocationConstraint": REGION},
        get_bucket_ownership_controls="SlowDown",
        get_bucket_versioning={"Status": "Enabled"},
    )
    results = by_id(health.check_bucket(s3, BUCKET, REGION, ACCOUNT))
    assert results["public-access"].status is Status.WARNING
    assert "access denied" in results["public-access"].advice
    assert "SlowDown" in results["ownership"].advice
    assert results["versioning"].status is Status.OK
    assert results["overwrite-protection"].status is Status.WARNING
    assert "older than this check" in results["overwrite-protection"].advice
    assert len(results) == 8


def test_head_bucket_denied_is_a_warning() -> None:
    s3 = Answers(
        **DENIED,
        head_bucket="403",
        list_buckets="AccessDenied",
        get_bucket_ownership_controls="AccessDenied",
        get_bucket_versioning="AccessDenied",
    )
    results = health.check_bucket(s3, BUCKET, REGION, ACCOUNT)
    assert results[0].status is Status.WARNING
    assert len(results) == 8


def test_only_read_calls(s3: Any) -> None:
    make_healthy(s3)
    calls: list[str] = []
    s3.meta.events.register("before-call.s3.*", lambda model, **_: calls.append(model.name))
    health.check_bucket(s3, BUCKET, REGION, ACCOUNT)
    assert calls
    assert all(name.startswith(("Get", "Head", "List")) for name in calls), calls


def test_connection_error_is_a_warning() -> None:
    from botocore.exceptions import EndpointConnectionError

    class Offline:
        def head_bucket(self, **_: Any) -> None:
            raise EndpointConnectionError(endpoint_url="https://s3.example")

        def __getattr__(self, name: str) -> Any:
            def fail(**_: Any) -> None:
                raise EndpointConnectionError(endpoint_url="https://s3.example")

            return fail

    results = health.check_bucket(Offline(), BUCKET, REGION, ACCOUNT)
    assert results[0].status is Status.WARNING
    assert all(r.status is Status.WARNING for r in results)


def test_unexpected_error_code_is_reported() -> None:
    error = ClientError({"Error": {"Code": "Teapot"}}, "HeadBucket")

    class Odd:
        def head_bucket(self, **_: Any) -> None:
            raise error

        def __getattr__(self, name: str) -> Any:
            def fail(**_: Any) -> None:
                raise error

            return fail

    results = health.check_bucket(Odd(), BUCKET, REGION, ACCOUNT)
    assert "Teapot" in results[0].advice


def test_every_call_names_the_bucket_owner() -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    class Recorder:
        def __getattr__(self, name: str) -> Any:
            def call(**kwargs: Any) -> dict[str, Any]:
                calls.append((name, kwargs))
                raise BotoCoreError()

            return call

    health.check_bucket(Recorder(), BUCKET, REGION, ACCOUNT)
    assert calls
    for name, kwargs in calls:
        assert kwargs.get("ExpectedBucketOwner") == ACCOUNT, name


def test_independent_checks_run_at_the_same_time(monkeypatch: pytest.MonkeyPatch) -> None:
    together = threading.Barrier(7, timeout=20)

    def slow(name: str) -> Any:
        def check(*_: object) -> health.Result:
            together.wait()  # passes only when all seven are being asked
            return health.Result(name, name, health.Status.OK)

        return check

    names = ["_public_access", "_encryption", "_ownership", "_versioning", "_lifecycle"]
    names += ["_restore_notification", "_overwrite_protection"]
    for name in names:
        monkeypatch.setattr(health, name, slow(name))
    found = health.Result("bucket", "bucket", health.Status.OK)
    monkeypatch.setattr(health, "_location", lambda *_: found)
    results = health.check_bucket(None, "icedepot-1", "eu-west-3", "1")
    assert [result.id for result in results] == ["bucket", *names]


@pytest.mark.parametrize("error", [ResponseParserError("odd"), XMLParseError("mismatched tag")])
def test_an_answer_that_is_not_from_aws_is_a_warning(error: Exception) -> None:
    """A hotel network answers with its own page. boto3 lets both errors through."""

    class Hotel:
        def __getattr__(self, _name: str) -> Callable[..., Any]:
            def answer(**_: object) -> None:
                raise error

            return answer

    results = health.check_bucket(Hotel(), BUCKET, REGION, ACCOUNT)
    assert len(results) == 8
    assert {(r.status, r.advice) for r in results} == {
        (Status.WARNING, "Could not check: the answer is not AWS's.")
    }
