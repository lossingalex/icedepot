# SPDX-License-Identifier: Apache-2.0
"""The archive flow as a job: specs/archive-page (core side). moto and temporary folders only."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import (
    archive_job,
    auth,
    awake,
    bucket_files,
    catalog,
    config,
    health,
    marker,
    rules,
    scanner,
    sync,
)
from icedepot.core import status as core_status
from icedepot.core.archive_job import ArchiveJob, Phase
from icedepot.core.report import Reason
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


@contextmanager
def busy_catalog(monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """A catalog another connection is writing to."""
    monkeypatch.setattr(catalog, "BUSY_TIMEOUT_S", 0.01)
    catalog.open_catalog().close()
    with closing(sqlite3.connect(catalog.catalog_path(), isolation_level=None)) as holder:
        holder.execute("BEGIN EXCLUSIVE")
        yield holder


def test_prepare_waits_for_a_catalog_that_is_written_to(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[None] = []
    original = catalog.open_read_only
    with busy_catalog(monkeypatch) as holder:

        def third_time(*given: Path) -> catalog.Catalog:
            opened.append(None)
            if len(opened) == 3:
                holder.execute("ROLLBACK")
            return original(*given)

        monkeypatch.setattr(catalog, "open_read_only", third_time)
        job = ArchiveJob(folder, keep_awake=AwakeCounter())
        job.prepare()
    assert job.view().phase is Phase.PLANNED and len(opened) == 3


def test_prepare_does_not_wait_for_a_busy_catalog_for_ever(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive_job, "CATALOG_WAIT_SECONDS", 0.05)
    with busy_catalog(monkeypatch):
        job = ArchiveJob(folder, keep_awake=AwakeCounter())
        job.prepare()
    state = job.view()
    assert state.phase is Phase.FAILED and "in use" in state.error


def test_stop_while_waiting_for_a_busy_catalog(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = catalog.open_read_only
    job = ArchiveJob(folder, keep_awake=AwakeCounter())

    def stopped(*given: Path) -> catalog.Catalog:
        job.stop()
        return original(*given)

    with busy_catalog(monkeypatch):
        monkeypatch.setattr(catalog, "open_read_only", stopped)
        job.prepare()
    assert job.view().phase is Phase.STOPPED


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
    assert "icedepot archive FOLDER --chunked" in state.error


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
    assert state.hashed == 0  # no file was read after the stop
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


def test_pause_then_stop_during_upload(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Paused after the first file, then stopped: the run ends as a stopped run."""
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    job.pause()  # no upload yet: nothing changes
    assert not job.view().paused
    job.set_speed_limit(10_000)
    original = archive_job.archive.carry_out
    seen: list[bool] = []

    def pause_after_first(*args: Any, **kwargs: Any) -> Any:
        progress = kwargs["progress"]
        pacer = kwargs["pacer"]
        assert pacer is job.pacer
        assert pacer.mbit == 10_000

        def first_then_pause(done: Any) -> None:
            progress(done)
            job.pause()

        def wait() -> None:
            seen.append(job.view().paused)
            if pacer.paused:
                job.stop()  # resumes first
                assert not pacer.paused

        kwargs["progress"] = first_then_pause
        monkeypatch.setattr(pacer, "wait", wait)
        return original(*args, **kwargs)

    monkeypatch.setattr(archive_job.archive, "carry_out", pause_after_first)
    job.upload(ready(session))
    state = job.view()
    assert seen[0] is False and True in seen
    assert state.phase is Phase.STOPPED
    assert state.result is not None
    assert [r.rel_path for r in state.result.results] == ["a.jpg"]
    assert not state.paused
    assert state.speed_limit == 10_000


def test_bytes_sent_and_time_left(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The part of the current file already sent counts, and pauses do not."""
    now = [0.0]
    job = ArchiveJob(folder, keep_awake=AwakeCounter(), clock=lambda: now[0])
    job.prepare(ready(session))
    assert (job.view().hashed_bytes, job.view().to_hash_bytes) == (23, 23)
    seen: list[tuple[int, float | None]] = []

    def look() -> None:
        state = job.view()
        seen.append((state.sent_bytes, state.seconds_left))

    def fake(*args: Any, **kwargs: Any) -> Any:
        pacer = kwargs["pacer"]
        look()  # nothing sent yet
        pacer.spend(5)
        now[0] = 5.0
        look()  # too early to guess
        now[0] = 20.0
        look()  # 5 of 13 bytes in 20 s
        job.pause()
        now[0] = 1000.0
        look()  # paused
        job.resume()
        look()  # the pause does not count
        pacer.spend(1000)  # sent again after network errors
        look()
        raise archive_job.Stopped

    monkeypatch.setattr(archive_job.archive, "carry_out", fake)
    with pytest.raises(archive_job.Stopped):
        job.upload(ready(session))
    assert seen == [(0, None), (5, None), (5, 32.0), (5, None), (5, 32.0), (13, 0.0)]


def test_speed_limit_out_of_range(folder: Path) -> None:
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    with pytest.raises(ValueError, match=r"0\.1 to 10,000"):
        job.set_speed_limit(0)
    assert job.view().speed_limit is None
    job.set_speed_limit(5)
    job.set_speed_limit(None)
    assert job.view().speed_limit is None
    assert job.pacer.mbit is None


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


# Two computers, one bucket (specs/catalog-sync: snapshots under the lock merge first)


def on_computer(monkeypatch: pytest.MonkeyPatch, data: Path) -> None:
    """Switch to the computer whose app data folder is ``data``."""
    monkeypatch.setenv("ICEDEPOT_DATA_DIR", str(data))


def catalog_keys() -> list[str]:
    with catalog.open_read_only() as cat:
        return sorted(obj.key for obj in cat.all_objects())


def archived(job: ArchiveJob, session: boto3.Session) -> archive_job.State:
    job.upload(ready(session))
    state = job.view()
    assert state.phase is Phase.DONE, state.error
    return state


def test_two_computers_archive_to_one_bucket(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    write(tmp_path / "seed" / "s.jpg", b"seed")
    write(tmp_path / "b1" / "one.jpg", b"from one")
    write(tmp_path / "b2" / "two.jpg", b"from two")

    on_computer(monkeypatch, one)
    seed = ArchiveJob(tmp_path / "seed", keep_awake=AwakeCounter())
    seed.prepare(ready(session))
    archived(seed, session)

    on_computer(monkeypatch, two)
    second = ArchiveJob(tmp_path / "b2", keep_awake=AwakeCounter())
    second.prepare(ready(session))  # syncs first: the seed comes down
    assert any(note.startswith("Downloaded") for note in second.view().catalog_notes)
    assert catalog_keys() == ["data/seed/s.jpg"]

    on_computer(monkeypatch, one)
    first = ArchiveJob(tmp_path / "b1", keep_awake=AwakeCounter())
    first.prepare(ready(session))
    assert archived(first, session).catalog_notes == []  # nothing newer: no merge

    on_computer(monkeypatch, two)
    state = archived(second, session)  # its catalog misses b1: merged before the snapshot
    assert any("merged it first" in note for note in state.catalog_notes)
    everything = ["data/b1/one.jpg", "data/b2/two.jpg", "data/seed/s.jpg"]
    assert catalog_keys() == everything
    s3 = session.client("s3")
    assert sync.sync(s3, BUCKET).action is sync.Action.UP_TO_DATE

    on_computer(monkeypatch, one)
    assert sync.sync(s3, BUCKET).action is sync.Action.DOWNLOADED
    assert catalog_keys() == everything


def test_plan_on_the_second_computer_sees_the_archive(
    tmp_path: Path, folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    on_computer(monkeypatch, tmp_path / "one")
    first = ArchiveJob(folder, keep_awake=AwakeCounter())
    first.prepare(ready(session))
    archived(first, session)

    on_computer(monkeypatch, tmp_path / "two")
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    state = job.view()
    assert state.phase is Phase.PLANNED, state.error
    assert state.to_do == 0  # already archived from the other computer
    assert any(note.startswith("Downloaded") for note in state.catalog_notes)


def test_plan_when_the_sync_fails_uses_the_local_catalog(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> None:
        raise sync.SyncError("the bucket's catalog snapshot cannot be used")

    monkeypatch.setattr(archive_job.sync, "sync", broken)
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    state = job.view()
    assert state.phase is Phase.PLANNED, state.error
    assert any("was not synced with the bucket" in line for line in state.warnings)


def test_plan_while_another_computer_holds_the_lock(folder: Path, session: boto3.Session) -> None:
    s3 = session.client("s3")
    with catalog.open_catalog() as cat:
        cat.add_object(
            bucket=BUCKET,
            key="data/old/x.jpg",
            collection="old",
            rel_path="x.jpg",
            size=1,
            sha256="ab" * 32,
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
        )
    marker.acquire(s3, BUCKET, device="other-mac")
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    state = job.view()
    assert state.phase is Phase.PLANNED, state.error
    assert state.warnings  # the sync waits for the lock: the plan still comes


def test_lost_lock_saves_no_snapshot(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    def taken(*_: object, **__: object) -> None:
        raise sync.LockLost(sync.LOCK_LOST)

    monkeypatch.setattr(archive_job.sync, "save_under_lock", taken)
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    state = archived(job, session)
    assert state.saved is None
    assert any(line.startswith("The archive lock was taken over") for line in state.warnings)


def test_a_lost_lock_stops_the_run_before_the_next_file(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    take = marker.acquire

    def lost_at_once(*args: Any, **options: Any) -> marker.Held:
        held = take(*args, **options)
        held.lost = True
        return held

    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    monkeypatch.setattr(marker, "acquire", lost_at_once)
    job.upload(ready(session))
    state = job.view()
    assert state.phase is Phase.STOPPED
    assert state.result is not None and state.result.archived == []
    assert marker.LOST_LOCK in state.warnings


def test_the_lock_is_given_back_in_the_middle_of_an_upload(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The system ends the program and does not wait for the file under way."""
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.give_lock_back()  # nothing to give back yet
    job.prepare(ready(session))
    s3 = session.client("s3")
    seen: list[marker.Lock | None] = []
    original = archive_job.archive.carry_out

    def ended(*args: Any, **kwargs: Any) -> Any:
        seen.append(marker.load(s3, BUCKET).marker.lock)
        job.give_lock_back()
        seen.append(marker.load(s3, BUCKET).marker.lock)
        return original(*args, **kwargs)

    monkeypatch.setattr(archive_job.archive, "carry_out", ended)
    job.upload(ready(session))
    assert seen[0] is not None and seen[1] is None
    job.give_lock_back()  # and after the end
    assert marker.load(s3, BUCKET).marker.lock is None


def test_rules_of_the_settings(folder: Path, session: boto3.Session) -> None:
    config.save(config.Settings(leave_out=rules.checked(["b*"], ["text"])))
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    state = job.view()
    assert state.scan is not None
    assert [item.file.rel_path for item in state.scan.ruled_out] == ["c.txt", "trip/b.jpg"]
    job.upload(ready(session))
    state = job.view()
    assert state.phase is Phase.DONE, state.error
    assert "data/2019/a.jpg" in keys(session) and "data/2019/c.txt" not in keys(session)
    assert state.report is not None and not state.report.whole_folder
    assert [item.rel_path for item in state.report.safe] == ["a.jpg"]
    assert {item.reason for item in state.report.not_safe} == {Reason.LEFT_OUT}
    # The report goes by the rules of the run, also when it is looked at later.
    config.save(config.Settings())
    again = job.report_now()
    assert again is not None and {item.reason for item in again.not_safe} == {Reason.LEFT_OUT}


def test_chosen_files_do_not_follow_the_settings(folder: Path, session: boto3.Session) -> None:
    config.save(config.Settings(leave_out=rules.checked(["*.jpg"])))
    job = ArchiveJob(folder, keep_awake=AwakeCounter(), names=("a.jpg",))
    job.prepare(ready(session))
    state = job.view()
    assert state.scan is not None
    assert [item.rel_path for item in state.scan.files] == ["a.jpg"]


def test_rules_that_cannot_be_read_stop_the_review(folder: Path, session: boto3.Session) -> None:
    path = config.save(config.Settings())
    path.write_text('leave_out_types = "film"\n', encoding="utf-8")
    job = ArchiveJob(folder, keep_awake=AwakeCounter())
    job.prepare(ready(session))
    state = job.view()
    assert state.phase is Phase.FAILED and "What to leave out" in (state.error or "")
    assert not state.can_upload
