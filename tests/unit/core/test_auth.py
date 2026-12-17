# SPDX-License-Identifier: Apache-2.0
"""Sign-in: specs/aws-sign-in. moto for the normal path, small fakes for the edge cases."""

from __future__ import annotations

import contextlib
import datetime as dt
from collections.abc import Iterator
from typing import Any

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError, NoCredentialsError
from moto import mock_aws

from icedepot.core import auth, config
from icedepot.core.auth import SignIn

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
