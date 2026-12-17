# SPDX-License-Identifier: Apache-2.0
"""Fake AWS overviews for web and CLI tests, so no test reaches a real AWS endpoint."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeAlias

from icedepot.core import auth, health, sign_in, status

ACCOUNT = "123456789012"
REGION = "eu-west-3"

OverviewFactory: TypeAlias = Callable[[], status.Overview]


def overview(
    state: auth.SignIn = auth.SignIn.NOT_SIGNED_IN,
    results: list[health.Result] | None = None,
    arn: str = f"arn:aws:iam::{ACCOUNT}:user/icedepot",
    detail: str = "",
    duration: sign_in.Duration | None = None,
) -> OverviewFactory:
    identity = (
        None
        if state in {auth.SignIn.NOT_SIGNED_IN, auth.SignIn.OFFLINE}
        else auth.Identity(ACCOUNT, arn)
    )
    connection = auth.Connection(state, REGION, identity, detail=detail)
    return lambda: status.Overview(connection, results or [], duration)


def all_ok() -> list[health.Result]:
    return [
        health.Result("bucket", "Bucket exists in the expected region", health.Status.OK),
        health.Result("public-access", "Public access is blocked", health.Status.OK),
    ]


def one_problem() -> list[health.Result]:
    return [
        health.Result("bucket", "Bucket exists in the expected region", health.Status.OK),
        health.Result(
            "public-access",
            "Public access is blocked",
            health.Status.PROBLEM,
            "Turn on all four Block Public Access settings.",
        ),
        health.Result(
            "lifecycle", "Lifecycle rules are in place", health.Status.WARNING, "Missing."
        ),
    ]
