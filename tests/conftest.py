# SPDX-License-Identifier: Apache-2.0
"""Test isolation (safety rule 1).

Tests use temporary folders and moto. They never read a real AWS profile and never reach a
real AWS account, unless the maintainer has set ICEDEPOT_TEST_BUCKET and the test is marked
``aws``.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

TEST_BUCKET_VARIABLE = "ICEDEPOT_TEST_BUCKET"

FAKE_AWS_ENVIRONMENT = {
    "AWS_ACCESS_KEY_ID": "testing",
    "AWS_SECRET_ACCESS_KEY": "testing",
    "AWS_SESSION_TOKEN": "testing",
    "AWS_SECURITY_TOKEN": "testing",
    "AWS_DEFAULT_REGION": "us-east-1",
    "AWS_REGION": "us-east-1",
}

# Variables that could point boto3 at a real account or profile.
REAL_AWS_VARIABLES = (
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
    "AWS_ROLE_ARN",
    "AWS_WEB_IDENTITY_TOKEN_FILE",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    "AWS_ENDPOINT_URL",
    "AWS_ENDPOINT_URL_S3",
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip tests marked ``aws`` unless a real test bucket is configured."""
    if os.environ.get(TEST_BUCKET_VARIABLE):
        return
    skip_aws = pytest.mark.skip(reason=f"real-bucket test: set {TEST_BUCKET_VARIABLE} to run it")
    for item in items:
        if "aws" in item.keywords:
            item.add_marker(skip_aws)


@pytest.fixture(autouse=True, scope="session")
def one_reading_of_boto_files() -> Iterator[None]:
    """Let all boto3 sessions share one loader, so its AWS description files are read once.

    Each new session reads and parses the same large JSON files again, which was more than a
    quarter of the test time. Clients of one session share a loader in the same way, and it
    only hands out these files: nothing about credentials, regions or requests is shared.
    """
    from functools import lru_cache

    import botocore.session

    with pytest.MonkeyPatch.context() as patch:
        shared = lru_cache(maxsize=None)(botocore.session.create_loader)
        patch.setattr(botocore.session, "create_loader", shared)
        yield


@pytest.fixture(autouse=True)
def isolated_aws(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Give every test except ``aws`` tests fake credentials and no real AWS profile."""
    if request.node.get_closest_marker("aws"):
        yield
        return
    for name in REAL_AWS_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    for name, value in FAKE_AWS_ENVIRONMENT.items():
        monkeypatch.setenv(name, value)
    aws_home = tmp_path / "aws-home"
    monkeypatch.setenv("AWS_CONFIG_FILE", str(aws_home / "config"))
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", str(aws_home / "credentials"))
    monkeypatch.setenv("AWS_LOGIN_CACHE_DIRECTORY", str(aws_home / "login"))
    # IceDepot's own app data folder (config.toml) also goes under tmp_path.
    monkeypatch.setenv("ICEDEPOT_DATA_DIR", str(tmp_path / "icedepot-data"))
    yield


@pytest.fixture(autouse=True, scope="session")
def one_moto_request_at_a_time() -> Iterator[None]:
    """Answer the requests to moto one after another, as its buckets are plain dictionaries.

    The app sends some requests side by side. S3 takes that; moto does not: listing a bucket
    while another thread deletes from it fails with a TypeError.
    """
    from threading import RLock

    from moto.core.botocore_stubber import BotocoreStubber

    lock, answer = RLock(), BotocoreStubber.process_request

    def one_at_a_time(self: BotocoreStubber, request: Any) -> Any:
        with lock:
            return answer(self, request)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(BotocoreStubber, "process_request", one_at_a_time)
        yield


@pytest.fixture(autouse=True)
def linux_media_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make thumbnails the same way on every computer: Linux, with the test ffmpeg.

    The ffmpeg comes from imageio-ffmpeg, a development dependency only. Tests of macOS
    Quick Look and of a missing ffmpeg pass their own fake tools.
    """
    import imageio_ffmpeg

    from icedepot.core import media

    tools = media.Tools(system="linux", ffmpeg=imageio_ffmpeg.get_ffmpeg_exe())
    monkeypatch.setattr(media, "default_tools", lambda: tools)


@pytest.fixture(autouse=True)
def no_keep_awake(monkeypatch: pytest.MonkeyPatch) -> None:
    """Act like a system without keep-awake, so no test keeps the real computer awake.

    Tests of keep-awake itself import ``keep_awake`` directly or pass their own fake.
    """
    from functools import partial

    from icedepot.core import awake

    monkeypatch.setattr(awake, "keep_awake", partial(awake.keep_awake, "test-system"))


@pytest.fixture(autouse=True)
def no_lock_at_work(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forget the archive locks an earlier test took and never gave back: a sign-out waits for
    the locks of its own process."""
    from icedepot.core import marker

    monkeypatch.setattr(marker, "_AT_WORK", marker._AtWork())
