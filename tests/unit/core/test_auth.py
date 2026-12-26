# SPDX-License-Identifier: Apache-2.0
"""Sign-in: specs/aws-sign-in. moto for the normal path, small fakes for the edge cases."""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.credentials import RefreshableCredentials
from botocore.exceptions import (
    ClientError,
    ConnectionClosedError,
    EndpointConnectionError,
    LoginInsufficientPermissions,
    NoCredentialsError,
    PartialCredentialsError,
    ReadTimeoutError,
)
from botocore.hooks import HierarchicalEmitter
from botocore.parsers import ResponseParserError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from moto import mock_aws

from icedepot.core import auth, config
from icedepot.core.auth import SignIn
from tests.aws_cli import signed_in

ACCOUNT = "123456789012"


@pytest.fixture
def moto() -> Iterator[None]:
    with mock_aws():
        yield


def test_names() -> None:
    assert auth.bucket_name(ACCOUNT, "eu-west-3") == "icedepot-123456789012-eu-west-3"
    assert auth.role_arn(ACCOUNT) == "arn:aws:iam::123456789012:role/IceDepotUser"
    assert auth.role_arn(ACCOUNT, auth.ADMIN_ROLE).endswith(":role/IceDepotAdmin")


def test_ready_with_moto(moto: None) -> None:
    connection = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert connection.state is SignIn.READY
    assert connection.identity is not None
    assert connection.identity.account_id == ACCOUNT
    assert not connection.identity.is_root
    assert connection.bucket == "icedepot-123456789012-eu-west-3"
    assert connection.client("s3").list_buckets()["Buckets"] == []


def test_role_credentials_come_from_assume_role(moto: None) -> None:
    connection = auth.connect(settings=config.Settings())
    assert connection.session is not None
    credentials = connection.session.get_credentials()
    assert credentials.method == "icedepot-assume-role"
    assert credentials.access_key != "testing"  # not the sign-in session's own key


def test_sign_in_session_is_kept_for_reads_about_itself(moto: None) -> None:
    connection = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert connection.sign_in_session is not None
    credentials = connection.sign_in_session.get_credentials()
    assert credentials.method != "icedepot-assume-role"  # the person's own sign-in
    iam = connection.sign_in_client("iam")
    assert iam.meta.service_model.service_name == "iam"


def test_sign_in_client_needs_a_session() -> None:
    with pytest.raises(RuntimeError):
        auth.Connection(SignIn.READY, "eu-west-3").sign_in_client("iam")


def test_no_secret_in_repr(moto: None) -> None:
    connection = auth.connect(settings=config.Settings())
    assert connection.session is not None
    assert connection.sign_in_session is not None
    secret = connection.session.get_credentials().get_frozen_credentials().secret_key
    for text in (repr(connection), str(connection), repr(connection.identity)):
        assert secret not in text
        assert "testing" not in text


def test_region_order(moto: None, monkeypatch: pytest.MonkeyPatch) -> None:
    assert (
        auth.connect(settings=config.Settings(region="ap-southeast-1")).region == "ap-southeast-1"
    )
    assert auth.connect(settings=config.Settings()).region == "us-east-1"  # from the environment
    monkeypatch.delenv("AWS_REGION")
    monkeypatch.delenv("AWS_DEFAULT_REGION")
    assert auth.connect(settings=config.Settings()).region == config.DEFAULT_REGION


def test_settings_loaded_from_config(moto: None) -> None:
    config.save(config.Settings(region="eu-central-1"))
    assert auth.connect().region == "eu-central-1"


def test_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    connection = auth.connect(settings=config.Settings())
    assert connection.state is SignIn.NOT_SIGNED_IN
    assert connection.identity is None
    assert connection.bucket is None
    with pytest.raises(RuntimeError):
        connection.client("s3")


class FakeSts:
    def __init__(self, caller: Any = None, assume: Any = None) -> None:
        self.caller = caller
        self.assume = assume

    def get_caller_identity(self) -> Any:
        if isinstance(self.caller, Exception):
            raise self.caller
        return self.caller

    def assume_role(self, **_: Any) -> Any:
        if isinstance(self.assume, Exception):
            raise self.assume
        return self.assume


class FakeSession:
    region_name = "us-east-1"

    def __init__(self, sts: FakeSts, credentials: Any = "present") -> None:
        self.sts = sts
        self.credentials = credentials
        self.events = HierarchicalEmitter()

    def get_credentials(self) -> Any:
        if isinstance(self.credentials, Exception):
            raise self.credentials
        return self.credentials

    def client(self, service: str, **_: Any) -> FakeSts:
        assert service == "sts"
        return self.sts


USER = {"Account": ACCOUNT, "Arn": f"arn:aws:iam::{ACCOUNT}:user/icedepot"}


def connect_with(sts: FakeSts, credentials: Any = "present") -> auth.Connection:
    return auth.connect(lambda: FakeSession(sts, credentials), config.Settings())


def client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "x"}}, "Op")


def test_root_session_is_not_used() -> None:
    root = {"Account": ACCOUNT, "Arn": f"arn:aws:iam::{ACCOUNT}:root"}
    connection = connect_with(FakeSts(caller=root, assume=AssertionError("never assumed")))
    assert connection.state is SignIn.ROOT
    assert connection.identity is not None
    assert connection.identity.name == "root user"
    assert connection.session is None


def test_identity_name() -> None:
    assert auth.Identity(ACCOUNT, USER["Arn"]).name == "icedepot"
    assumed = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/Admin/alex")
    assert assumed.name == "alex"


def test_setup_missing() -> None:
    connection = connect_with(FakeSts(caller=USER, assume=client_error("AccessDenied")))
    assert connection.state is SignIn.SETUP_MISSING
    assert connection.identity is not None


def test_setup_missing_other_error() -> None:
    connection = connect_with(FakeSts(caller=USER, assume=client_error("Throttling")))
    assert connection.state is SignIn.SETUP_MISSING
    assert connection.detail == "Throttling"


def test_offline_before_sign_in() -> None:
    offline = EndpointConnectionError(endpoint_url="https://sts.amazonaws.com")
    connection = connect_with(FakeSts(caller=offline))
    assert connection.state is SignIn.OFFLINE
    assert "cannot be reached" in connection.detail


NO_ANSWER = [
    ConnectionClosedError(endpoint_url="https://sts.amazonaws.com"),
    ReadTimeoutError(endpoint_url="https://sts.amazonaws.com"),
    ResponseParserError("the page of a hotel network"),
]


@pytest.mark.parametrize("problem", NO_ANSWER)
def test_no_answer_from_aws_is_offline(problem: Exception) -> None:
    """The line ends, AWS is too slow, or something else than AWS answers."""
    first = connect_with(FakeSts(caller=problem))
    assert first.state is SignIn.OFFLINE and first.identity is None
    then = connect_with(FakeSts(caller=USER, assume=problem))
    assert then.state is SignIn.OFFLINE and then.identity is not None
    assert then.detail == "AWS cannot be reached."
    signed = auth.Connection(
        SignIn.READY,
        "us-east-1",
        then.identity,
        sign_in_session=FakeSession(FakeSts(caller=USER, assume=problem)),  # type: ignore[arg-type]
    )
    with pytest.raises(auth.AdminUnavailable, match=r"^AWS cannot be reached\.$"):
        auth.admin_client(signed)


def test_another_error_of_the_aws_library_never_escapes() -> None:
    connection = connect_with(
        FakeSts(caller=USER, assume=PartialCredentialsError(provider="x", cred_var="y"))
    )
    assert connection.state is SignIn.NOT_SIGNED_IN
    assert connection.detail == "PartialCredentialsError"


def test_offline_at_assume_role() -> None:
    offline = EndpointConnectionError(endpoint_url="https://sts.amazonaws.com")
    assert connect_with(FakeSts(caller=USER, assume=offline)).state is SignIn.OFFLINE


@pytest.mark.parametrize("code", ["ExpiredToken", "InvalidClientTokenId"])
def test_expired_sign_in(code: str) -> None:
    connection = connect_with(FakeSts(caller=client_error(code)))
    assert connection.state is SignIn.NOT_SIGNED_IN
    assert "ended" in connection.detail


def test_other_sts_error() -> None:
    connection = connect_with(FakeSts(caller=client_error("Weird")))
    assert connection.state is SignIn.NOT_SIGNED_IN
    assert "Weird" in connection.detail


def test_no_credentials_error() -> None:
    connection = connect_with(FakeSts(caller=USER), credentials=NoCredentialsError())
    assert connection.state is SignIn.NOT_SIGNED_IN


def test_no_credentials_at_all() -> None:
    assert connect_with(FakeSts(caller=USER), credentials=None).state is SignIn.NOT_SIGNED_IN


def test_other_botocore_error() -> None:
    from botocore.exceptions import PartialCredentialsError

    error = PartialCredentialsError(provider="env", cred_var="AWS_SECRET_ACCESS_KEY")
    connection = connect_with(FakeSts(caller=error))
    assert connection.state is SignIn.NOT_SIGNED_IN
    assert connection.detail == "PartialCredentialsError"


def test_expiry_as_datetime_is_accepted() -> None:
    expiry = dt.datetime.now(dt.UTC) + dt.timedelta(hours=1)
    answer = {
        "Credentials": {
            "AccessKeyId": "ASIAFAKE",
            "SecretAccessKey": "fake-secret",
            "SessionToken": "fake-token",
            "Expiration": expiry,
        }
    }
    sts = FakeSts(caller=USER, assume=answer)

    class Session(FakeSession):
        def client(self, service: str, **kwargs: Any) -> FakeSts:
            return self.sts

    connection = auth.connect(lambda: Session(sts), config.Settings())
    assert connection.state is SignIn.READY
    assert connection.session is not None
    frozen = connection.session.get_credentials().get_frozen_credentials()
    assert frozen.access_key == "ASIAFAKE"
    assert "fake-secret" not in repr(connection)


def test_s3_client_names_the_bucket_owner(moto: None) -> None:
    connection = auth.connect(settings=config.Settings(region="eu-west-3"))
    s3 = connection.client("s3")
    headers: list[dict[str, str]] = []
    s3.meta.events.register(
        "before-send.s3", lambda request, **_: headers.append(dict(request.headers))
    )
    with contextlib.suppress(ClientError):  # no such bucket in moto; only the request matters
        s3.head_bucket(Bucket="icedepot-123456789012-eu-west-3")
    owner = headers[-1]["x-amz-expected-bucket-owner"]
    assert (owner.decode() if isinstance(owner, bytes) else owner) == ACCOUNT


def test_broken_config_file_is_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    folder = config.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / config.CONFIG_FILE).write_text("region = [broken", encoding="utf-8")
    connection = auth.connect(lambda: pytest.fail("no AWS session without settings"))
    assert connection.state is SignIn.NOT_SIGNED_IN
    assert "not valid TOML" in connection.detail


def test_missing_profile_is_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_PROFILE", "no-such-profile")
    connection = auth.connect(settings=config.Settings())
    assert connection.state is SignIn.NOT_SIGNED_IN
    assert "no-such-profile" in connection.detail


# --- After a sign-out ----------------------------------------------------------------


def test_nothing_made_before_a_sign_out_asks_aws(moto: None) -> None:
    before = auth.connect(settings=config.Settings(region="eu-west-3"))
    held = before.client("s3")
    held.list_buckets()
    auth.let_go()
    with pytest.raises(auth.SignedOut):
        held.list_buckets()
    with pytest.raises(auth.SignedOut):
        before.client("s3").list_buckets()  # a client made after it, from the old session
    with pytest.raises(auth.SignedOut):
        before.sign_in_client("sts").get_caller_identity()
    with pytest.raises(auth.AdminUnavailable, match="has ended"):
        auth.admin_client(before)
    again = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert again.client("s3").list_buckets()["Buckets"] == []  # a new sign-in works


def test_admin_keys_end_with_a_sign_out_too(moto: None) -> None:
    admin = auth.admin_client(auth.connect(settings=config.Settings(region="eu-west-3")))
    admin.list_buckets()
    auth.let_go()
    with pytest.raises(auth.SignedOut):
        admin.list_buckets()


def test_role_keys_are_not_renewed_after_a_sign_out(moto: None) -> None:
    connection = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert connection.session is not None
    credentials = connection.session.get_credentials()
    assert isinstance(credentials, RefreshableCredentials)
    auth.let_go()
    credentials._expiry_time = dt.datetime.now(dt.UTC)
    with pytest.raises(auth.SignedOut):
        credentials.get_frozen_credentials()


def test_a_sign_out_while_connecting(moto: None) -> None:
    """Signed out between the two questions of ``connect``: nobody is signed in."""

    class Leaves(FakeSts):
        def get_caller_identity(self) -> dict[str, str]:
            auth.let_go()
            return USER

        def assume_role(self, **_: Any) -> dict[str, Any]:
            raise auth.SignedOut

    connection = connect_with(Leaves())
    assert connection.state is SignIn.NOT_SIGNED_IN and connection.detail == auth.ENDED
    assert connection.session is None


def test_a_user_without_rights_says_so(moto: None) -> None:
    """What AWS answers once the setup stack took the rights of the user away."""

    class Refuses(FakeSts):
        def get_caller_identity(self) -> dict[str, str]:
            raise LoginInsufficientPermissions

    connection = connect_with(Refuses())
    assert connection.state is SignIn.NOT_SIGNED_IN and connection.detail == auth.NO_RIGHTS


def test_a_sign_out_while_the_sign_in_is_read(moto: None) -> None:
    def read_then_leave() -> boto3.Session:
        session = boto3.Session()
        auth.let_go()
        return session

    connection = auth.connect(read_then_leave, config.Settings(region="eu-west-3"))
    assert connection.state is SignIn.NOT_SIGNED_IN and connection.detail == auth.ENDED


def test_a_sign_out_while_aws_gives_the_role(moto: None) -> None:
    class Leaves(FakeSts):
        def assume_role(self, **_: Any) -> Any:
            auth.let_go()
            return self.assume

    answer = boto3.client("sts").assume_role(RoleArn=auth.role_arn(ACCOUNT), RoleSessionName="test")
    connection = connect_with(Leaves(USER, answer))
    assert connection.ended
    with pytest.raises(auth.SignedOut):
        connection.client("s3").list_buckets()


def test_nobody_connects_while_the_sign_in_is_removed(moto: None) -> None:
    before = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert not before.ended and before.somebody
    with auth.signing_out():
        meanwhile = auth.connect(lambda: pytest.fail("the sign-in must not be read now"))
        assert meanwhile.state is SignIn.NOT_SIGNED_IN and meanwhile.detail == auth.ENDED
        assert not meanwhile.somebody
        with pytest.raises(auth.SignedOut):
            before.client("s3").list_buckets()
    assert before.ended
    with pytest.raises(RuntimeError), auth.signing_out():
        raise RuntimeError
    again = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert again.state is SignIn.READY and not again.ended


def test_why_aws_did_not_answer() -> None:
    assert auth.no_answer(auth.SignedOut()) == "You signed out of AWS"
    assert "(EndpointConnectionError)" in auth.no_answer(EndpointConnectionError(endpoint_url="x"))


# --- A real sign-in file ---------------------------------------------------------------


@pytest.fixture
def sign_in_file(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, list[str]]]:
    """A sign-in as ``aws login`` keeps it, whose keys have to be renewed, and a stand-in for
    AWS's sign-in service on this computer that signs the person out before it answers."""
    for name in [name for name in os.environ if name.startswith("AWS_") and "KEY" in name]:
        monkeypatch.delenv(name)
    monkeypatch.delenv("AWS_SESSION_TOKEN")
    token = signed_in(monkeypatch)
    key = ec.generate_private_key(ec.SECP256R1())
    form = (serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL)
    old = {"accessKeyId": "ASIAOLD", "secretAccessKey": "x", "sessionToken": "x"}
    kept = {
        "accessToken": {**old, "accountId": ACCOUNT, "expiresAt": "2026-01-01T00:00:00Z"},
        "refreshToken": "r",
        "clientId": "c",
        "dpopKey": key.private_bytes(*form, serialization.NoEncryption()).decode(),
    }
    token.write_text(json.dumps(kept), encoding="utf-8")
    asked: list[str] = []

    class SignInService(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            asked.append(self.path)
            auth.let_go()
            token.unlink()
            new = {"accessKeyId": "ASIANEW", "secretAccessKey": "x", "sessionToken": "x"}
            body = json.dumps({"accessToken": new, "expiresIn": 900, "refreshToken": "n"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), SignInService)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("AWS_ENDPOINT_URL_SIGNIN", here)
    monkeypatch.setenv("AWS_ENDPOINT_URL_STS", here)
    monkeypatch.setenv("NO_PROXY", "*")
    yield token, asked
    server.shutdown()
    server.server_close()


def test_a_renewal_under_way_does_not_bring_the_sign_in_back(
    sign_in_file: tuple[Path, list[str]],
) -> None:
    token, asked = sign_in_file
    connection = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert len(asked) == 1  # AWS renewed it, but too late
    assert not token.exists()
    assert connection.state is SignIn.NOT_SIGNED_IN and connection.detail == auth.ENDED


def test_no_sign_in_file(sign_in_file: tuple[Path, list[str]]) -> None:
    token, asked = sign_in_file
    token.unlink()
    connection = auth.connect(settings=config.Settings(region="eu-west-3"))
    assert connection.state is SignIn.NOT_SIGNED_IN and connection.detail == auth.ENDED
    assert not asked
