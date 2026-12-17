# SPDX-License-Identifier: Apache-2.0
"""The archive flow as a job: specs/archive-page (core side). moto and temporary folders only."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import archive_job, auth, awake, bucket_files, catalog, health, marker, scanner
from icedepot.core import status as core_status
from icedepot.core.archive_job import ArchiveJob, Phase
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@pytest.fixture
def session() -> Iterator[boto3.Session]:
    with mock_aws():
        boto_session = boto3.Session(region_name=REGION)
        make_bucket(boto_session.client("s3"))
        emulate_checksums(boto_session)
        yield boto_session


def ready(
    session: boto3.Session, results: list[health.Result] | None = None
) -> archive_job.OverviewProvider:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = core_status.Overview(connection, fakes.all_ok() if results is None else results)
    return lambda: overview


class AwakeCounter:
    def __init__(self, state: awake.State = awake.State.ON) -> None:
        self.entered = 0
        self.state = state

    @contextmanager
    def __call__(self) -> Iterator[awake.Awake]:
        self.entered += 1
        yield awake.Awake(self.state, "test reason")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "2019"
    write(root / "a.jpg", b"0123456789")
    write(root / "trip" / "b.jpg", b"0123456789")
    write(root / "c.txt", b"abc")
    return root


def keys(session: boto3.Session) -> list[str]:
    listed = session.client("s3").list_objects_v2(Bucket=BUCKET)
    return sorted(item["Key"] for item in listed.get("Contents", []))


def test_prepare_plans_and_estimates_without_writing(folder: Path, session: boto3.Session) -> None:
    counter = AwakeCounter()
    job = ArchiveJob(folder, keep_awake=counter)
    job.prepare(ready(session))
    state = job.view()
    assert state.phase is Phase.PLANNED, state.error
    assert state.collection == "2019"
    assert (state.to_hash, state.hashed) == (3, 3)
    assert state.to_do == 3  # two uploads and one alias
    assert state.to_do_bytes == 13
    assert state.bucket == BUCKET
    assert state.region == REGION
    assert state.ready
    assert state.estimate.estimate is not None
    assert state.can_upload
    assert counter.entered == 1
    assert keys(session) == []
    with catalog.open_read_only() as cat:
        assert cat.object_count() == 0


def test_prepare_without_sign_in_uses_the_local_region(folder: Path) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(fakes.overview())
    state = job.view()
    assert state.phase is Phase.PLANNED
    assert state.bucket is None
    assert not state.ready
    assert state.region == "us-east-1"


def test_prepare_of_a_missing_folder_fails(tmp_path: Path) -> None:
    job = ArchiveJob(tmp_path / "missing", keep_awake=AwakeCounter())
    job.prepare()
    state = job.view()
    assert state.phase is Phase.FAILED
    assert state.error
    assert not state.can_upload


def test_prepare_not_enough_space(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*_: object, **__: object) -> None:
        raise scanner.NotEnoughSpace(3_000_000_000, 1_000_000_000)

    monkeypatch.setattr(scanner, "hash_files", full)
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare()
    state = job.view()
    assert state.phase is Phase.FAILED
    assert "3.0 GB free" in state.error
    assert "1.0 GB free" in state.error


def test_stop_during_hashing(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    original = scanner.hash_files

    def stop_then_hash(*args: Any, **kwargs: Any) -> scanner.HashResult:
        job.stop()
        return original(*args, **kwargs)

    monkeypatch.setattr(scanner, "hash_files", stop_then_hash)
    job.prepare()
    state = job.view()
    assert state.phase is Phase.STOPPED
    assert state.hashed == 1
    assert state.plan is None


def test_keep_awake_failure_is_a_warning(folder: Path) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter(awake.State.FAILED))
    job.prepare()
    state = job.view()
    assert state.phase is Phase.PLANNED
    assert state.warnings == ["IceDepot could not keep this computer awake: test reason."]


def test_upload_archives_verifies_and_reports(folder: Path, session: boto3.Session) -> None:
    counter = AwakeCounter()
    job = ArchiveJob(folder, keep_awake=counter)
    job.prepare(ready(session))
    job.upload(ready(session))
    state = job.view()
    assert state.phase is Phase.DONE, state.error
    assert counter.entered == 2
    assert state.result is not None
    assert len(state.result.archived) == 2
    assert state.result.manifest_key is not None
    assert (state.done, state.done_bytes) == (3, 13)
    assert state.report is not None
    assert state.report.whole_folder
    assert state.saved is not None
    assert state.readme_outcome is not None
    assert not state.can_upload
    found = keys(session)
    assert "data/2019/a.jpg" in found
    assert bucket_files.README_KEY in found
    s3 = session.client("s3")
    loaded = marker.load(s3, BUCKET)
    assert loaded.marker.lock is None
    assert loaded.marker.catalog is not None
    assert loaded.marker.catalog.snapshot == state.saved.key
    with pytest.raises(RuntimeError):
        job.upload(ready(session))


def test_upload_not_signed_in(folder: Path, session: boto3.Session) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(fakes.overview())
    job.upload(fakes.overview())
    state = job.view()
    assert state.phase is Phase.FAILED
    assert state.sign_in is auth.SignIn.NOT_SIGNED_IN
    assert state.can_upload  # the plan is kept for another try after signing in
    assert keys(session) == []


def test_upload_with_a_bucket_problem(folder: Path, session: boto3.Session) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    job.upload(ready(session, fakes.one_problem()))
    state = job.view()
    assert state.phase is Phase.FAILED
    assert BUCKET in state.error
    assert [r.title for r in state.problems] == ["Public access is blocked"]
    assert keys(session) == []


def test_upload_while_another_computer_holds_the_lock(folder: Path, session: boto3.Session) -> None:
    marker.acquire(session.client("s3"), BUCKET, device="other-mac")
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    job.upload(ready(session))
    state = job.view()
    assert state.phase is Phase.FAILED
    assert state.lock_device == "other-mac"
    assert "Nothing was uploaded" in state.error
    assert not [key for key in keys(session) if key.startswith("data/")]


def test_stop_during_upload_keeps_what_is_verified(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    original = archive_job.archive.carry_out

    def stop_after_first(*args: Any, **kwargs: Any) -> Any:
        progress = kwargs["progress"]

        def first_then_stop(done: Any) -> None:
            progress(done)
            job.stop()

        kwargs["progress"] = first_then_stop
        return original(*args, **kwargs)

    monkeypatch.setattr(archive_job.archive, "carry_out", stop_after_first)
    job.upload(ready(session))
    state = job.view()
    assert state.phase is Phase.STOPPED
    assert state.result is not None
    assert state.result.interrupted
    assert [r.rel_path for r in state.result.results] == ["a.jpg"]
    assert marker.load(session.client("s3"), BUCKET).marker.lock is None


def test_fail_ends_a_job(folder: Path) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.fail("boom")
    state = job.view()
    assert state.phase is Phase.FAILED
    assert not state.running


def test_format_size() -> None:
    assert archive_job.format_size(1) == "1 byte"
    assert archive_job.format_size(999) == "999 bytes"
    assert archive_job.format_size(1500) == "1.5 KB"
    assert archive_job.format_size(2_000_000_000_000) == "2.0 TB"


def connected(session: boto3.Session, region: str) -> archive_job.OverviewProvider:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, region, identity, session=session)
    overview = core_status.Overview(connection, fakes.all_ok())
    return lambda: overview


def test_upload_refuses_a_plan_made_for_another_bucket(
    folder: Path, session: boto3.Session
) -> None:
    first = ArchiveJob(folder, keep_awake=AwakeCounter())
    first.prepare(ready(session))
    first.upload(ready(session))
    assert first.view().phase is Phase.DONE
    other = f"icedepot-{ACCOUNT}-eu-west-1"
    make_bucket(session.client("s3"), other)
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    assert job.view().to_do == 0
    job.upload(connected(session, "eu-west-1"))
    state = job.view()
    assert state.phase is Phase.FAILED
    assert f"made for the bucket {BUCKET}" in state.error
    listed = session.client("s3").list_objects_v2(Bucket=other, Prefix="data/")
    assert "Contents" not in listed


def test_prepare_without_sign_in_uses_the_last_account(
    folder: Path, session: boto3.Session
) -> None:
    first = ArchiveJob(folder, keep_awake=AwakeCounter())
    first.prepare(ready(session))
    first.upload(ready(session))
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(fakes.overview())
    state = job.view()
    assert state.phase is Phase.PLANNED
    assert state.to_do == 0  # already archived in the bucket of this account and region
    assert archive_job.local_bucket(BUCKET) == BUCKET
    assert archive_job.local_bucket(None) is None
    assert archive_job.local_bucket("my-own-bucket") is None
