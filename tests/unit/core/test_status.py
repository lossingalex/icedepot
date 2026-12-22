# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import boto3
import pytest
from botocore.stub import Stubber
from moto import mock_aws

from icedepot.core import auth, bucket_files, config, health, marker, sign_in, status

from .test_health import make_healthy


@pytest.fixture
def moto() -> Iterator[None]:
    with mock_aws():
        yield


def ready() -> auth.Connection:
    return auth.connect(settings=config.Settings(region="eu-west-3"))


def test_healthy_overview(moto: None) -> None:
    make_healthy(boto3.client("s3", region_name="eu-west-3"))
    result = status.overview(ready)
    assert result.connection.state is auth.SignIn.READY
    assert len(result.results) == 8
    assert result.healthy


def test_the_lock_of_another_run_is_found(moto: None) -> None:
    s3 = boto3.client("s3", region_name="eu-west-3")
    make_healthy(s3)
    assert status.overview(ready).lock is None
    connection = ready()
    held = marker.acquire(s3, str(connection.bucket), device="laptop")
    found = status.overview(ready)
    assert found.lock == held.lock
    assert found.healthy
    s3.put_object(Bucket=connection.bucket, Key=bucket_files.MARKER_KEY, Body=b"{bad")
    assert status.overview(ready).lock is None  # not a reason to fail the overview


def test_missing_bucket_is_not_healthy(moto: None) -> None:
    result = status.overview(ready)
    assert [r.status for r in result.results] == [health.Status.PROBLEM]
    assert not result.healthy


@pytest.mark.parametrize(
    "state", [auth.SignIn.NOT_SIGNED_IN, auth.SignIn.ROOT, auth.SignIn.OFFLINE]
)
def test_no_health_check_without_the_role(state: auth.SignIn) -> None:
    def connect() -> Any:
        return auth.Connection(state, "us-east-1")

    result = status.overview(connect)
    assert result.results == []
    assert not result.healthy


class _SignInSession:
    """Stands in for the sign-in session: hands out one stubbed IAM client."""

    def __init__(self, client: Any) -> None:
        self._client = client
        self.services: list[str] = []

    def client(self, service: str, **_: Any) -> Any:
        self.services.append(service)
        return self._client


def _iam_with(seconds: int | None) -> tuple[Any, Stubber]:
    client = boto3.client(
        "iam", region_name="us-east-1", aws_access_key_id="testing", aws_secret_access_key="testing"
    )
    login: dict[str, Any] = {
        "UserName": "icedepot",
        "CreateDate": datetime(2026, 12, 17, tzinfo=UTC),
    }
    if seconds is not None:
        login["MaxSigninSessionDuration"] = seconds
    stub = Stubber(client)
    stub.add_response("get_login_profile", {"LoginProfile": login}, {"UserName": "icedepot"})
    return client, stub


def _ready_as(arn: str, session: Any) -> auth.Connection:
    identity = auth.Identity("123456789012", arn)
    return auth.Connection(auth.SignIn.READY, "eu-west-3", identity, sign_in_session=session)


def test_sign_in_duration_read_with_the_sign_in_session() -> None:
    client, stub = _iam_with(7_776_000)
    session = _SignInSession(client)
    with stub:
        duration = status.sign_in_duration(
            _ready_as("arn:aws:iam::123456789012:user/icedepot", session)
        )
    assert duration == sign_in.Duration(7_776_000)
    assert session.services == ["iam"]


def test_sign_in_duration_unset() -> None:
    client, stub = _iam_with(None)
    with stub:
        duration = status.sign_in_duration(
            _ready_as("arn:aws:iam::123456789012:user/icedepot", _SignInSession(client))
        )
    assert duration is not None and duration.short


def test_no_sign_in_duration_for_other_identities() -> None:
    session = _SignInSession(None)
    arn = "arn:aws:sts::123456789012:assumed-role/Admin/me"
    assert status.sign_in_duration(_ready_as(arn, session)) is None
    assert session.services == []  # no IAM call at all
    assert status.sign_in_duration(auth.Connection(auth.SignIn.READY, "eu-west-3")) is None


def test_overview_carries_the_sign_in_duration(moto: None) -> None:
    make_healthy(boto3.client("s3", region_name="eu-west-3"))
    result = status.overview(ready)
    # moto's caller is not an IAM user ARN, so nothing is read and the overview is unchanged.
    assert result.sign_in_duration is None
    assert result.healthy


def test_mfa_is_read_with_the_sign_in_session() -> None:
    client = boto3.client("iam", region_name="us-east-1")
    session = _SignInSession(client)
    with Stubber(client) as stub:
        stub.add_response("list_mfa_devices", {"MFADevices": []}, {"UserName": "icedepot"})
        found = status.mfa_on(_ready_as("arn:aws:iam::123456789012:user/icedepot", session))
    assert found is False
    assert session.services == ["iam"]


def test_no_mfa_call_for_other_identities() -> None:
    session = _SignInSession(None)
    arn = "arn:aws:sts::123456789012:assumed-role/Admin/me"
    assert status.mfa_on(_ready_as(arn, session)) is None
    assert session.services == []
    assert status.mfa_on(auth.Connection(auth.SignIn.READY, "eu-west-3")) is None
