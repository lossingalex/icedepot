# SPDX-License-Identifier: Apache-2.0
"""The sign-in duration read and its wording: specs/aws-sign-in. No AWS call (botocore Stubber)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import boto3
import pytest
from botocore.exceptions import EndpointConnectionError
from botocore.stub import Stubber

from icedepot.core import sign_in

ARN = "arn:aws:iam::123456789012:user/icedepot"


def iam() -> Any:
    return boto3.client(
        "iam",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )


def profile(seconds: int | None) -> dict[str, Any]:
    login: dict[str, Any] = {
        "UserName": "icedepot",
        "CreateDate": datetime(2026, 12, 17, tzinfo=UTC),
        "PasswordResetRequired": False,
    }
    if seconds is not None:
        login["MaxSigninSessionDuration"] = seconds
    return {"LoginProfile": login}


@pytest.mark.parametrize(
    ("seconds", "label"),
    [
        (7_776_000, "90 days"),
        (86_400, "1 day"),
        (7 * 86_400, "7 days"),
        (3_600, "1 hour"),
        (43_200, "12 hours"),
        (90_000, "25 hours"),
    ],
)
def test_describe(seconds: int, label: str) -> None:
    assert sign_in.describe(seconds) == label


@pytest.mark.parametrize(
    ("arn", "name"),
    [
        (ARN, "icedepot"),
        ("arn:aws:iam::123456789012:user/team/photos/alex", "alex"),
        ("arn:aws-cn:iam::123456789012:user/icedepot", "icedepot"),
        ("arn:aws:iam::123456789012:root", None),
        ("arn:aws:sts::123456789012:assumed-role/IceDepotUser/icedepot", None),
        ("arn:aws:sts::123456789012:federated-user/someone", None),
        ("arn:aws:iam::123456789012:user/", None),
        ("not-an-arn:user/x", None),
    ],
)
def test_iam_user_name(arn: str, name: str | None) -> None:
    assert sign_in.iam_user_name(arn) == name


def test_ninety_days_needs_no_advice() -> None:
    duration = sign_in.Duration(7_776_000)
    assert duration.label == "90 days"
    assert not duration.short
    assert duration.advice == ""
    assert duration.sentence == 'Your "aws login" sign-in lasts up to 90 days.'


def test_not_set_is_aws_default_and_short() -> None:
    duration = sign_in.Duration(None)
    assert duration.label == "12 hours (AWS's default)"
    assert duration.effective_seconds == 43_200
    assert duration.short
    assert "SignInDays 90" in duration.advice
    assert "IAM console" in duration.advice
    assert "docs/aws-access.md" in duration.advice
    assert '"aws login" again' in duration.advice


@pytest.mark.parametrize(("days", "short"), [(1, True), (6, True), (7, False), (30, False)])
def test_short_below_a_week(days: int, short: bool) -> None:
    assert sign_in.Duration(days * 86_400).short is short


def test_read_set_duration() -> None:
    client = iam()
    with Stubber(client) as stub:
        stub.add_response("get_login_profile", profile(7_776_000), {"UserName": "icedepot"})
        assert sign_in.read_duration(client, ARN) == sign_in.Duration(7_776_000)
        stub.assert_no_pending_responses()


def test_read_unset_duration() -> None:
    client = iam()
    with Stubber(client) as stub:
        stub.add_response("get_login_profile", profile(None), {"UserName": "icedepot"})
        assert sign_in.read_duration(client, ARN) == sign_in.Duration(None)


@pytest.mark.parametrize("code", ["AccessDenied", "NoSuchEntity", "ServiceFailure"])
def test_refused_read_gives_nothing(code: str) -> None:
    client = iam()
    with Stubber(client) as stub:
        stub.add_client_error("get_login_profile", code)
        assert sign_in.read_duration(client, ARN) is None


def test_offline_read_gives_nothing() -> None:
    class Offline:
        def get_login_profile(self, **_: Any) -> Any:
            raise EndpointConnectionError(endpoint_url="https://iam.amazonaws.com")

    assert sign_in.read_duration(Offline(), ARN) is None


def test_no_call_for_a_role_session() -> None:
    class Refuse:
        def get_login_profile(self, **_: Any) -> Any:
            raise AssertionError("no IAM call for a role session")

    arn = "arn:aws:sts::123456789012:assumed-role/SomeRole/me"
    assert sign_in.read_duration(Refuse(), arn) is None


@pytest.mark.parametrize("on", [True, False])
def test_read_mfa_of_the_user_itself(on: bool) -> None:
    client = iam()
    device = {
        "UserName": "icedepot",
        "SerialNumber": "arn:aws:iam::123456789012:mfa/phone",
        "EnableDate": datetime(2026, 12, 17, tzinfo=UTC),
    }
    with Stubber(client) as stub:
        answer = {"MFADevices": [device] if on else []}
        stub.add_response("list_mfa_devices", answer, {"UserName": "icedepot"})
        assert sign_in.read_mfa(client, ARN) is on


def test_read_mfa_refused_or_not_a_user_is_unknown() -> None:
    client = iam()
    with Stubber(client) as stub:
        stub.add_client_error("list_mfa_devices", "AccessDenied")
        assert sign_in.read_mfa(client, ARN) is None
    assert sign_in.read_mfa(client, "arn:aws:iam::123456789012:root") is None
