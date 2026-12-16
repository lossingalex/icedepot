# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import auth, config, health, status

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
    assert len(result.results) == 7
    assert result.healthy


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
