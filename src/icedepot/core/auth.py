# SPDX-License-Identifier: Apache-2.0
"""Find the person's AWS sign-in and work through the least-privilege IceDepot role.

Credentials come only from the boto3 default chain (including `aws login` sessions). They stay
in this process: IceDepot never asks for, shows, logs or stores them (safety rule 4).
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import Enum
from typing import Any

import boto3
import botocore.session
from botocore.config import Config
from botocore.credentials import RefreshableCredentials
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    HTTPClientError,
    LoginInsufficientPermissions,
    LoginRefreshRequired,
    LoginTokenLoadError,
    NoCredentialsError,
    TokenRetrievalError,
)
from botocore.exceptions import ConnectionError as BotoConnectionError
from botocore.parsers import ResponseParserError

from icedepot.core import config, delete_limit

USER_ROLE = "IceDepotUser"
ADMIN_ROLE = "IceDepotAdmin"
ROLE_SESSION_NAME = "icedepot"
ROLE_SESSION_SECONDS = 3600

CLIENT_CONFIG = Config(
    connect_timeout=5,
    read_timeout=20,
    retries={"max_attempts": 2, "mode": "standard"},
    user_agent_appid="icedepot",
)

_SIGNED_OUT_CODES = frozenset(
    {"ExpiredToken", "ExpiredTokenException", "InvalidClientTokenId", "UnrecognizedClientException"}
)
# No answer (the line ended, or AWS was too slow), or one that is not from AWS, such as the page of
# a hotel network.
_NO_ANSWER = (BotoConnectionError, HTTPClientError, ResponseParserError)
_NO_ROLE_CODES = frozenset({"AccessDenied", "AccessDeniedException", "NoSuchEntity"})


ENDED = "Your AWS sign-in has ended."
# AWS does not renew the sign-in of a user without the policy SignInLocalDevelopmentAccess. The
# setup gives it, and takes it away again from a user whose name an update of the stack changed.
NO_RIGHTS = "AWS does not let this user sign in to IceDepot any more."


class SignedOut(BotoCoreError):  # type: ignore[misc]
    """The person signed out since this session was made. Nothing was sent to AWS."""

    fmt = "You signed out of AWS"


# What boto3 raises when there is no sign-in it can use (any more).
_SIGNED_OUT = (
    NoCredentialsError,
    TokenRetrievalError,
    LoginRefreshRequired,
    LoginTokenLoadError,
    SignedOut,
)


def no_answer(error: BotoCoreError) -> str:
    """Why a request got no answer from AWS, for a message to the person."""
    if isinstance(error, SignedOut):
        return SignedOut.fmt
    return f"AWS could not be reached or answered in an unexpected way ({type(error).__name__})"


class _SignOuts:
    """How many sign-outs this process has seen, and whether one is under way."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._count = 0
        self._under_way = False

    def count(self) -> int:
        with self._guard:
            return self._count

    def add(self) -> None:
        with self._guard:
            self._count += 1

    def begin(self) -> None:
        with self._guard:
            self._count += 1
            self._under_way = True

    def end(self) -> None:
        with self._guard:
            self._under_way = False

    def to_connect(self) -> int | None:
        """The count for a new session, or None while the sign-in is being removed."""
        with self._guard:
            return None if self._under_way else self._count


_sign_outs = _SignOuts()


def let_go() -> None:
    """Never use again any credentials this process holds. Each session and client made until
    now raises SignedOut instead of asking AWS; ``connect`` makes new ones."""
    _sign_outs.add()


@contextmanager
def signing_out() -> Iterator[None]:
    """While the sign-in is removed: ``let_go``, and ``connect`` finds nobody signed in. A session
    made meanwhile could renew the sign-in, and botocore would save it after it was removed."""
    _sign_outs.begin()
    try:
        yield
    finally:
        _sign_outs.end()


def _until_sign_out(session: boto3.Session, made: int) -> None:
    """Let the clients of ``session`` ask AWS only while there was no sign-out since ``made``.

    Looked at before the keys are renewed, and again before each request leaves: botocore goes on
    with the keys it has when a renewal fails. A renewal of the sign-in is also refused once it is
    answered, before botocore saves it: it would bring back what the person just removed.
    """

    def refuse(**_: Any) -> None:
        if _sign_outs.count() != made:
            raise SignedOut()

    for moment in ("before-call", "before-send", "after-call.signin"):
        session.events.register(moment, refuse)


class SignIn(Enum):
    NOT_SIGNED_IN = "not-signed-in"
    OFFLINE = "offline"
    ROOT = "root"
    SETUP_MISSING = "setup-missing"
    READY = "ready"


@dataclass(frozen=True)
class Identity:
    account_id: str
    arn: str

    @property
    def is_root(self) -> bool:
        return self.arn.endswith(":root")

    @property
    def name(self) -> str:
        return "root user" if self.is_root else self.arn.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Connection:
    """The result of signing in. `session` uses IceDepotUser credentials and is never shown.

    `sign_in_session` is the person's own sign-in (from the boto3 chain), kept only for the
    sign-in itself: to read its duration and MFA, and to read and change how long it can delete
    (core.delete_limit). It is never shown either.
    """

    state: SignIn
    region: str
    identity: Identity | None = None
    detail: str = ""
    session: boto3.Session | None = field(default=None, repr=False, compare=False)
    sign_in_session: boto3.Session | None = field(default=None, repr=False, compare=False)
    made: int | None = field(default=None, repr=False, compare=False)  # how many sign-outs before

    @property
    def ended(self) -> bool:
        """Whether the person signed out since: what it says about them is no longer so."""
        return self.made is not None and self.made != _sign_outs.count()

    @property
    def somebody(self) -> bool:
        """Whether somebody is signed in on this computer, also when AWS does not answer or they
        cannot use the archive."""
        return self.identity is not None or self.state is SignIn.OFFLINE

    @property
    def bucket(self) -> str | None:
        return bucket_name(self.identity.account_id, self.region) if self.identity else None

    def client(self, service: str) -> Any:
        """A client with IceDepotUser credentials. S3 calls name the expected bucket owner."""
        if self.session is None:
            raise RuntimeError("Not signed in through the IceDepot role.")
        client = self.session.client(service, region_name=self.region, config=CLIENT_CONFIG)
        if service == "s3" and self.identity is not None:
            expect_bucket_owner(client, self.identity.account_id)
        return client

    def sign_in_client(self, service: str) -> Any:
        """A client with the person's own sign-in, only for what is about that sign-in."""
        if self.sign_in_session is None:
            raise RuntimeError("No sign-in session.")
        return self.sign_in_session.client(service, region_name=self.region, config=CLIENT_CONFIG)


def expect_bucket_owner(s3: Any, account_id: str) -> None:
    """Make every S3 call that can carry ExpectedBucketOwner carry this account.

    A bucket with IceDepot's name in someone else's account is then refused by S3,
    so no file or setting is ever sent to or read from it.
    """

    def add_owner(params: dict[str, Any], model: Any, **_: Any) -> None:
        if "ExpectedBucketOwner" in model.input_shape.members:
            params.setdefault("ExpectedBucketOwner", account_id)

    s3.meta.events.register("provide-client-params.s3", add_owner)


def bucket_name(account_id: str, region: str) -> str:
    return f"icedepot-{account_id}-{region}"


def role_arn(account_id: str, role: str = USER_ROLE) -> str:
    return f"arn:aws:iam::{account_id}:role/{role}"


def resolve_region(settings: config.Settings, session: boto3.Session) -> str:
    return settings.region or session.region_name or config.DEFAULT_REGION


def _error_code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def _role_session(base: boto3.Session, arn: str, region: str) -> boto3.Session:
    """A session whose credentials come from AssumeRole and refresh themselves."""
    made = _sign_outs.count()
    sts = base.client("sts", region_name=region, config=CLIENT_CONFIG)

    def fetch() -> dict[str, str]:
        answer = sts.assume_role(
            RoleArn=arn, RoleSessionName=ROLE_SESSION_NAME, DurationSeconds=ROLE_SESSION_SECONDS
        )["Credentials"]
        expiry = answer["Expiration"]
        if isinstance(expiry, datetime):
            expiry = expiry.astimezone(UTC).isoformat()
        return {
            "access_key": answer["AccessKeyId"],
            "secret_key": answer["SecretAccessKey"],
            "token": answer["SessionToken"],
            "expiry_time": str(expiry),
        }

    credentials = RefreshableCredentials.create_from_metadata(
        metadata=fetch(), refresh_using=fetch, method="icedepot-assume-role"
    )
    core_session = botocore.session.get_session()
    core_session._credentials = credentials  # the documented way to inject refreshable credentials
    session = boto3.Session(botocore_session=core_session, region_name=region)
    _until_sign_out(session, made)
    return session


def connect(
    session_factory: Callable[[], boto3.Session] = boto3.Session,
    settings: config.Settings | None = None,
) -> Connection:
    """Find the sign-in session, check who it is, and assume IceDepotUser."""
    made = _sign_outs.to_connect()
    if made is None:
        return Connection(SignIn.NOT_SIGNED_IN, config.DEFAULT_REGION, detail=ENDED)
    return replace(_connect(session_factory, settings, made), made=made)


def _connect(
    session_factory: Callable[[], boto3.Session], settings: config.Settings | None, made: int
) -> Connection:
    try:
        settings = settings if settings is not None else config.load()
    except config.ConfigError as error:
        return Connection(SignIn.NOT_SIGNED_IN, config.DEFAULT_REGION, detail=str(error))
    try:
        base = session_factory()
        region = resolve_region(settings, base)
        if base.region_name is None and session_factory is boto3.Session:
            # An ``aws login`` session renews itself in a region. The sign-ins of older AWS CLIs
            # do not say which one, and the profile may have none.
            base = boto3.session.Session(region_name=region)
        _until_sign_out(base, made)
    except BotoCoreError as error:  # for example ProfileNotFound: AWS_PROFILE names no profile
        return Connection(
            SignIn.NOT_SIGNED_IN,
            settings.region or config.DEFAULT_REGION,
            detail=f"Your AWS settings cannot be read: {error}",
        )
    try:
        if base.get_credentials() is None:
            return Connection(SignIn.NOT_SIGNED_IN, region)
        caller = base.client("sts", region_name=region, config=CLIENT_CONFIG).get_caller_identity()
    except _SIGNED_OUT:
        return Connection(SignIn.NOT_SIGNED_IN, region, detail=ENDED)
    except _NO_ANSWER:
        return Connection(SignIn.OFFLINE, region, detail="AWS cannot be reached.")
    except ClientError as error:
        if _error_code(error) in _SIGNED_OUT_CODES:
            return Connection(SignIn.NOT_SIGNED_IN, region, detail=ENDED)
        return Connection(SignIn.NOT_SIGNED_IN, region, detail=f"AWS said: {_error_code(error)}.")
    except LoginInsufficientPermissions:
        return Connection(SignIn.NOT_SIGNED_IN, region, detail=NO_RIGHTS)
    except BotoCoreError as error:
        return Connection(SignIn.NOT_SIGNED_IN, region, detail=type(error).__name__)

    identity = Identity(account_id=str(caller["Account"]), arn=str(caller["Arn"]))
    if identity.is_root:
        return Connection(SignIn.ROOT, region, identity)
    try:
        session = _role_session(base, role_arn(identity.account_id), region)
    except _SIGNED_OUT:
        return Connection(SignIn.NOT_SIGNED_IN, region, detail=ENDED)
    except _NO_ANSWER:
        return Connection(SignIn.OFFLINE, region, identity, detail="AWS cannot be reached.")
    except ClientError as error:
        if _error_code(error) in _NO_ROLE_CODES:
            return Connection(SignIn.SETUP_MISSING, region, identity)
        return Connection(SignIn.SETUP_MISSING, region, identity, detail=_error_code(error))
    except BotoCoreError as error:
        return Connection(SignIn.NOT_SIGNED_IN, region, detail=type(error).__name__)
    return Connection(SignIn.READY, region, identity, session=session, sign_in_session=base)


class AdminUnavailable(Exception):
    """The IceDepotAdmin role cannot be used now. The text says why; nothing was done."""


class AdminNeedsMfa(AdminUnavailable):
    """AWS wants a more recent sign-in with MFA. ``text`` has fixed words only, fit for a page."""

    def __init__(self, limit: delete_limit.Limit = delete_limit.UNKNOWN) -> None:
        self.text = delete_limit.refusal(limit)
        super().__init__(self.text)


def admin_client(connection: Connection, service: str = "s3") -> Any:
    """A client with IceDepotAdmin credentials, for deleting from the archive only.

    Assumed from the person's own sign-in for one hour. AWS allows it only for a sign-in made
    with MFA, as recent as the person chose (core.delete_limit). S3 calls name the expected
    bucket owner. Raises AdminUnavailable, or AdminNeedsMfa.
    """
    if connection.sign_in_session is None or connection.identity is None:
        raise AdminUnavailable("Not signed in. Sign in with `aws login`, then try again.")
    arn = role_arn(connection.identity.account_id, ADMIN_ROLE)
    try:
        session = _role_session(connection.sign_in_session, arn, connection.region)
    except _SIGNED_OUT:
        raise AdminUnavailable(f"{ENDED} Sign in again with `aws login`.") from None
    except _NO_ANSWER:
        raise AdminUnavailable("AWS cannot be reached.") from None
    except ClientError as error:
        if _error_code(error) in _NO_ROLE_CODES:
            iam = connection.sign_in_client("iam")
            raise AdminNeedsMfa(delete_limit.read(iam, connection.identity.arn)) from None
        raise AdminUnavailable(
            f"AWS refused the IceDepotAdmin role: {_error_code(error)}."
        ) from None
    except BotoCoreError as error:
        raise AdminUnavailable(f"The IceDepotAdmin role cannot be used: {error}.") from None
    client = session.client(service, region_name=connection.region, config=CLIENT_CONFIG)
    if service == "s3":
        expect_bucket_owner(client, connection.identity.account_id)
    return client
