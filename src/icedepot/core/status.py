# SPDX-License-Identifier: Apache-2.0
"""What the home page and `icedepot status` show: the sign-in state and the bucket health."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from icedepot.core import auth, health


@dataclass(frozen=True)
class Overview:
    connection: auth.Connection
    results: list[health.Result] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return (
            self.connection.state is auth.SignIn.READY
            and bool(self.results)
            and not health.has_problem(self.results)
        )


def overview(connect: Callable[[], auth.Connection] = auth.connect) -> Overview:
    connection = connect()
    if (
        connection.state is not auth.SignIn.READY
        or connection.bucket is None
        or connection.identity is None
    ):
        return Overview(connection)
    results = health.check_bucket(
        connection.client("s3"),
        connection.bucket,
        connection.region,
        connection.identity.account_id,
    )
    return Overview(connection, results)
