# SPDX-License-Identifier: Apache-2.0
"""What the overview, the health page and `icedepot status` show: the sign-in and the
bucket health."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace

from icedepot.core import auth, health, marker, sign_in


@dataclass(frozen=True)
class Overview:
    connection: auth.Connection
    results: list[health.Result] = field(default_factory=list)
    sign_in_duration: sign_in.Duration | None = None
    lock: marker.Lock | None = None  # the archive lock in the bucket, expired or not

    @property
    def healthy(self) -> bool:
        return (
            self.connection.state is auth.SignIn.READY
            and bool(self.results)
            and not health.has_problem(self.results)
        )


def steps(connect: Callable[[], auth.Connection] = auth.connect) -> Iterator[Overview]:
    """The overview as it becomes known: the sign-in, then the bucket checks too, then the
    duration of the sign-in too. Without a usable sign-in there is only the first."""
    connection = connect()
    yield Overview(connection)
    if (
        connection.state is not auth.SignIn.READY
        or connection.bucket is None
        or connection.identity is None
    ):
        return
    with ThreadPoolExecutor(1, "icedepot-lock-look") as aside:
        lock = aside.submit(read_lock, connection)
        results = health.check_bucket(
            connection.client("s3"),
            connection.bucket,
            connection.region,
            connection.identity.account_id,
        )
        found = Overview(connection, results, lock=lock.result())
    yield found
    yield replace(found, sign_in_duration=sign_in_duration(connection))


def read_lock(connection: auth.Connection) -> marker.Lock | None:
    """The archive lock in the bucket. None too when it cannot be read: the bucket checks and
    the next archive say why. Never fails the overview."""
    try:
        return marker.load(connection.client("s3"), str(connection.bucket)).marker.lock
    except marker.MarkerError:
        return None


def overview(connect: Callable[[], auth.Connection] = auth.connect) -> Overview:
    """The whole overview."""
    *_, last = steps(connect)
    return last


def sign_in_duration(connection: auth.Connection) -> sign_in.Duration | None:
    """The signed-in IAM user's sign-in duration, or None. Never fails the overview."""
    if connection.identity is None or connection.sign_in_session is None:
        return None
    if sign_in.iam_user_name(connection.identity.arn) is None:
        return None  # not an IAM user: no call
    return sign_in.read_duration(connection.sign_in_client("iam"), connection.identity.arn)


def mfa_on(connection: auth.Connection) -> bool | None:
    """Whether the signed-in IAM user has an MFA device, or None when IceDepot cannot tell."""
    if connection.identity is None or connection.sign_in_session is None:
        return None
    if sign_in.iam_user_name(connection.identity.arn) is None:
        return None  # not an IAM user: no call
    return sign_in.read_mfa(connection.sign_in_client("iam"), connection.identity.arn)
