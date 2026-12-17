# SPDX-License-Identifier: Apache-2.0
"""The sign-in duration function inside the template, run against a fake IAM endpoint.

Every request the function sends is caught before it leaves (botocore's before-send event), so
nothing reaches AWS. The response to CloudFormation is caught at urllib.request.urlopen.
"""

from __future__ import annotations

import json
import types
import urllib.request
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import boto3
import pytest
from botocore.awsrequest import AWSResponse
from cfnlint.decode import decode

TEMPLATE = Path(str(files("icedepot") / "aws" / "icedepot-setup.yaml"))
NS = "https://iam.amazonaws.com/doc/2010-05-08/"
OK = (
    200,
    f'<UpdateLoginProfileResponse xmlns="{NS}"><ResponseMetadata><RequestId>r</RequestId>'
    "</ResponseMetadata></UpdateLoginProfileResponse>",
)


def error(code: str) -> tuple[int, str]:
    return (
        400 if code != "NoSuchEntity" else 404,
        f'<ErrorResponse xmlns="{NS}"><Error><Type>Sender</Type><Code>{code}</Code>'
        f"<Message>test</Message></Error><RequestId>r</RequestId></ErrorResponse>",
    )


class _Raw:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def stream(self, **_: Any) -> Iterator[bytes]:
        yield self._body


class FakeIam:
    """Stands in for the `boto3` module inside the function: real clients, fake endpoint."""

    def __init__(self, *answers: tuple[int, str]) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []

    def client(self, service: str, **_: Any) -> Any:
        client = boto3.client(
            service,
            region_name="us-east-1",
            aws_access_key_id="testing",
            aws_secret_access_key="testing",
        )
        client.meta.events.register("before-send.iam", self.send)
        return client

    def send(self, request: Any, **_: Any) -> AWSResponse:
        body = request.body.decode() if isinstance(request.body, bytes) else request.body
        auth = request.headers.get("Authorization", b"")
        self.requests.append(
            {
                "url": request.url,
                "auth": auth.decode() if isinstance(auth, bytes) else auth,
                "body": {k: v[0] for k, v in parse_qs(body).items()},
            }
        )
        status, xml = self.answers.pop(0)
        return AWSResponse(request.url, status, {}, _Raw(xml.encode()))


@pytest.fixture
def responses(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    class Answer:
        def __enter__(self) -> Answer:
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self) -> bytes:
            return b""

    def urlopen(request: urllib.request.Request, timeout: float = 0) -> Answer:
        assert isinstance(request.data, bytes)
        sent.append(
            {
                "url": request.full_url,
                "method": request.get_method(),
                "body": json.loads(request.data),
            }
        )
        return Answer()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("AWS_MAX_ATTEMPTS", "1")  # the function's own retries, not botocore's
    return sent


def load_function(fake: FakeIam) -> types.ModuleType:
    decoded, _ = decode(str(TEMPLATE))
    source = decoded["Resources"]["SignInDurationFunction"]["Properties"]["Code"]["ZipFile"]
    module = types.ModuleType("index")
    exec(compile(str(source), "index.py", "exec"), module.__dict__)  # noqa: S102 (our own template)
    module.boto3 = fake  # type: ignore[attr-defined]
    module.WAIT_SECONDS = 0  # type: ignore[attr-defined]
    return module


def event(request_type: str, days: str = "90", **extra: Any) -> dict[str, Any]:
    return {
        "RequestType": request_type,
        "ResponseURL": "https://cloudformation-custom-resource-response.example/answer",
        "StackId": "arn:aws:cloudformation:us-east-1:123456789012:stack/icedepot/x",
        "RequestId": "request-1",
        "LogicalResourceId": "SignInDuration",
        "ResourceType": "Custom::IceDepotSignInDuration",
        "ResourceProperties": {"ServiceToken": "arn", "UserName": "icedepot", "Days": days},
        **extra,
    }


def test_create_sets_90_days_on_the_wire(responses: list[dict[str, Any]]) -> None:
    fake = FakeIam(OK)
    assert load_function(fake).handler(event("Create")) == "90 days"
    [request] = fake.requests
    # Added after boto3's parameter check, so an older boto3 in the Lambda runtime sends it too.
    assert request["body"] == {
        "Action": "UpdateLoginProfile",
        "Version": "2010-05-08",
        "UserName": "icedepot",
        "MaxSigninSessionDuration": "7776000",
    }
    endpoint = urlsplit(request["url"])
    assert (endpoint.scheme, endpoint.hostname) == ("https", "iam.amazonaws.com")
    assert request["auth"].startswith("AWS4-HMAC-SHA256 ")  # signed by botocore, body included
    [answer] = responses
    assert answer["method"] == "PUT"
    assert answer["url"] == event("Create")["ResponseURL"]
    assert answer["body"]["Status"] == "SUCCESS"
    assert answer["body"]["PhysicalResourceId"] == "icedepot-sign-in-duration-icedepot"
    assert answer["body"]["Data"] == {"Result": "90 days"}
    for key in ["StackId", "RequestId", "LogicalResourceId"]:
        assert answer["body"][key] == event("Create")[key]


def test_update_sets_the_new_value(responses: list[dict[str, Any]]) -> None:
    fake = FakeIam(OK)
    update = event("Update", "7", PhysicalResourceId="icedepot-sign-in-duration-icedepot")
    assert load_function(fake).handler(update) == "7 days"
    assert fake.requests[0]["body"]["MaxSigninSessionDuration"] == str(7 * 86400)
    assert responses[0]["body"]["PhysicalResourceId"] == "icedepot-sign-in-duration-icedepot"


def test_never_sends_a_password(responses: list[dict[str, Any]]) -> None:
    fake = FakeIam(OK)
    load_function(fake).handler(event("Create", "1"))
    body = fake.requests[0]["body"]
    assert body["MaxSigninSessionDuration"] == "86400"
    assert "Password" not in body
    assert "PasswordResetRequired" not in body


def test_retries_while_the_new_user_appears(responses: list[dict[str, Any]]) -> None:
    fake = FakeIam(error("NoSuchEntity"), error("AccessDenied"), OK)
    assert load_function(fake).handler(event("Create")) == "90 days"
    assert len(fake.requests) == 3
    assert responses[0]["body"]["Data"] == {"Result": "90 days"}


def test_refused_call_still_answers_success(responses: list[dict[str, Any]]) -> None:
    fake = FakeIam(error("ValidationError"))
    result = load_function(fake).handler(event("Create"))
    assert len(fake.requests) == 1  # not a code worth retrying
    assert result.startswith("Not set (ValidationError).")
    assert "IAM console" in result
    [answer] = responses
    assert answer["body"]["Status"] == "SUCCESS"  # the archive setup is kept
    assert answer["body"]["Data"]["Result"] == result


def test_gives_up_after_the_retries(responses: list[dict[str, Any]]) -> None:
    function = load_function(FakeIam())
    fake = FakeIam(*[error("Throttling")] * function.TRIES)
    function.boto3 = fake
    assert function.handler(event("Create")).startswith("Not set (Throttling)")
    assert len(fake.requests) == function.TRIES
    assert responses[0]["body"]["Status"] == "SUCCESS"


@pytest.mark.parametrize("days", ["0", "91", "abc"])
def test_bad_days_are_not_sent(responses: list[dict[str, Any]], days: str) -> None:
    fake = FakeIam()
    assert load_function(fake).handler(event("Create", days)).startswith("Not set (")
    assert fake.requests == []
    assert responses[0]["body"]["Status"] == "SUCCESS"


def test_delete_clears_the_setting(responses: list[dict[str, Any]]) -> None:
    fake = FakeIam(OK)
    delete = event("Delete", PhysicalResourceId="icedepot-sign-in-duration-icedepot")
    assert load_function(fake).handler(delete) == "Cleared"
    [request] = fake.requests
    assert request["body"] == {
        "Action": "UpdateLoginProfile",
        "Version": "2010-05-08",
        "UserName": "icedepot",
        "ResetMaxSigninSessionDuration": "true",
    }
    assert responses[0]["body"]["PhysicalResourceId"] == "icedepot-sign-in-duration-icedepot"


def test_delete_of_a_user_already_gone_succeeds(responses: list[dict[str, Any]]) -> None:
    fake = FakeIam(error("NoSuchEntity"))
    delete = event("Delete", PhysicalResourceId="icedepot-sign-in-duration-old")
    assert load_function(fake).handler(delete) == "Not cleared (NoSuchEntity)"
    assert len(fake.requests) == 1  # one try only
    assert responses[0]["body"]["Status"] == "SUCCESS"
    assert responses[0]["body"]["PhysicalResourceId"] == "icedepot-sign-in-duration-old"


def test_log_line_holds_no_user_data(
    responses: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    load_function(FakeIam(OK)).handler(event("Create"))
    logged = capsys.readouterr().out
    assert json.loads(logged) == {"RequestType": "Create", "Result": "90 days"}
