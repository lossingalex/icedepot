# SPDX-License-Identifier: Apache-2.0
"""Chunked mode for cloud-synced folders: specs/chunked-archive. moto and temporary folders."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import archive, catalog, chunks, cost, plan, scanner, storage
from tests.s3_checksums import BUCKET, REGION, emulate_checksums, make_bucket

GB = chunks.GB


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        emulate_checksums(client)
        yield client


@pytest.fixture
def app_dir(tmp_path: Path) -> Path:
    return tmp_path / "app"


def write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def item(name: str, size: int, cloud_only: bool = False) -> scanner.ScannedFile:
    return scanner.ScannedFile(name, Path(name), size, 1, cloud_only)


def names(chunk: chunks.Chunk) -> list[str]:
    return [entry.rel_path for entry in chunk.files]


def cloud_only_size(monkeypatch: pytest.MonkeyPatch, size: int) -> None:
    """Mark files of ``size`` bytes as cloud-only, as macOS or Windows would."""
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: st.st_size == size)


def snapshot(folder: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(folder)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


# Chunk size


def test_chunk_size_range() -> None:
    assert chunks.chunk_bytes(5) == 5 * GB
    assert chunks.chunk_bytes(1) == GB
    with pytest.raises(ValueError, match="from 1 to 1,000 GB"):
        chunks.chunk_bytes(0.5)
    with pytest.raises(ValueError, match="from 1 to 1,000 GB"):
        chunks.chunk_bytes(2000)


# Splitting


def test_split_by_download_size_in_scan_order() -> None:
    files = [
        item("a.jpg", 3, cloud_only=True),
        item("b.jpg", 3, cloud_only=True),
        item("local.jpg", 50),
        item("c.jpg", 3, cloud_only=True),
        item("d.jpg", 1, cloud_only=True),
    ]
    parts = chunks.split(files, 6)
    assert [names(chunk) for chunk in parts.chunks] == [
        ["a.jpg", "b.jpg", "local.jpg"],
        ["c.jpg", "d.jpg"],
    ]
    assert [chunk.number for chunk in parts.chunks] == [1, 2]
    assert parts.chunks[0].cloud_only_bytes == 6
    assert parts.chunks[0].total_bytes == 56
    assert parts.files == 5
    assert parts.cloud_only_bytes == 10


def test_file_larger_than_a_chunk_gets_its_own() -> None:
    files = [item("a.jpg", 2, True), item("big.mov", 50, True), item("b.jpg", 2, True)]
    parts = chunks.split(files, 10)
    assert [names(chunk) for chunk in parts.chunks] == [["a.jpg"], ["big.mov"], ["b.jpg"]]


def test_local_files_make_one_chunk() -> None:
    parts = chunks.split([item("a.jpg", 10 * GB), item("b.jpg", 10 * GB)], GB)
    assert len(parts.chunks) == 1
    assert parts.chunks[0].needed_bytes == 0


def test_needed_bytes_keep_one_gb_to_spare() -> None:
    chunk = chunks.Chunk(1, (item("a.jpg", 5, True),))
    assert chunk.needed_bytes == 5 + scanner.FREE_SPACE_HEADROOM


def test_no_files_no_chunk() -> None:
    assert chunks.split([], GB).chunks == []


def test_files_already_archived_are_not_read_again(app_dir: Path) -> None:
    files = [item("done.jpg", 4, True), item("touched.jpg", 4, True), item("new.jpg", 4, True)]
    with catalog.open_catalog(app_dir) as cat:
        for name, mtime in (("done.jpg", 1), ("touched.jpg", 2)):
            cat.add_object(
                key=f"data/photos/{name}",
                collection="photos",
                rel_path=name,
                size=4,
                sha256=hashlib.sha256(name.encode()).hexdigest(),
                mtime_ns=mtime,
                status=catalog.STATUS_VERIFIED,
                bucket=BUCKET,
            )
        parts = chunks.split(files, GB, collection="photos", archive_catalog=cat, bucket=BUCKET)
        assert [entry.rel_path for entry in parts.known] == ["done.jpg"]
        assert parts.known_bytes == 4
        assert names(parts.chunks[0]) == ["touched.jpg", "new.jpg"]
        other = chunks.split(files, GB, collection="photos", archive_catalog=cat, bucket="other")
        assert other.known == []
        none = chunks.split(files, GB, collection="photos", archive_catalog=cat, bucket=None)
        assert none.known == []


# Waiting for space


def test_refresh_reads_the_cloud_only_flag_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path / "a.jpg", b"12345")
    chunk = chunks.Chunk(1, (scanner.ScannedFile("a.jpg", tmp_path / "a.jpg", 1, 1, True),))
    fresh = chunks.refresh(chunk)
    assert fresh.files[0].cloud_only is False
    assert fresh.files[0].size == 5
    gone = chunks.Chunk(1, (scanner.ScannedFile("x.jpg", tmp_path / "x.jpg", 7, 1, True),))
    assert chunks.refresh(gone) == gone


def test_waits_until_the_chunk_fits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "a.jpg", b"12345")
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: True)
    chunk = chunks.Chunk(1, (scanner.ScannedFile("a.jpg", tmp_path / "a.jpg", 5, 1, True),))
    needed = 5 + scanner.FREE_SPACE_HEADROOM
    free = iter([10, 20, needed])
    sleeps: list[float] = []
    told: list[tuple[int, int]] = []
    ready = chunks.wait_for_space(
        chunk,
        tmp_path,
        disk_usage=lambda _: next(free),
        sleep=sleeps.append,
        waiting=lambda n, f: told.append((n, f)),
        poll=3,
    )
    assert ready is not None
    assert told == [(needed, 10)]
    assert sleeps == [3, 3]
    assert (tmp_path / "a.jpg").read_bytes() == b"12345"


def test_no_wait_when_it_fits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "a.jpg", b"1")
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: True)
    chunk = chunks.Chunk(1, (scanner.ScannedFile("a.jpg", tmp_path / "a.jpg", 1, 1, True),))
    ready = chunks.wait_for_space(
        chunk,
        tmp_path,
        disk_usage=lambda _: 10 * GB,
        sleep=lambda _: pytest.fail("waited"),
        waiting=lambda n, f: pytest.fail("told"),
    )
    assert ready is not None


def test_stop_while_waiting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "a.jpg", b"1")
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: True)
    chunk = chunks.Chunk(1, (scanner.ScannedFile("a.jpg", tmp_path / "a.jpg", 1, 1, True),))
    ready = chunks.wait_for_space(
        chunk, tmp_path, disk_usage=lambda _: 0, sleep=lambda _: None, stop=lambda: True
    )
    assert ready is None


# Upper-bound estimate


def test_unread_plan_counts_every_file_as_uploaded() -> None:
    files = [item("a.jpg", 10), item("b.txt", 20)]
    upper = chunks.unread_plan(files, "photos", BUCKET)
    assert upper.count(plan.Action.UPLOAD) == 2
    assert upper.bytes(plan.Action.UPLOAD) == 30
    assert upper.entries[0].key == "data/photos/a.jpg"
    prices = cost.prices_for(REGION)
    assert prices is not None
    assert cost.estimate(upper, prices).files == 2


# Carrying out


def chunked_folder(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(folder / "a.jpg", b"A" * 40)
    write(folder / "b.jpg", b"B" * 40)
    write(folder / "trip" / "c.jpg", b"A" * 40)  # same content as a.jpg
    write(folder / "trip" / "d.txt", b"local")
    cloud_only_size(monkeypatch, 40)


def run_chunks(
    folder: Path, s3: Any, app_dir: Path, size: int = 50, **extra: Any
) -> chunks.ChunkedRun:
    listing = scanner.scan(folder)
    parts = chunks.split(listing.files, size)
    return chunks.carry_out_in_chunks(
        parts.chunks,
        root=folder,
        collection="photos",
        s3=s3,
        bucket=BUCKET,
        source=folder,
        open_catalog=lambda: catalog.open_catalog(app_dir),
        part_size=storage.MIN_PART_SIZE,
        **extra,
    )


def test_chunks_are_archived_one_after_the_other(
    tmp_path: Path, s3: Any, app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "photos"
    chunked_folder(folder, monkeypatch)
    before = snapshot(folder)
    planned: list[int] = []
    finished: list[int] = []
    room = iter([10, 10])
    told: list[tuple[int, int, int]] = []
    run = run_chunks(
        folder,
        s3,
        app_dir,
        disk_usage=lambda _: next(room, 10 * GB),
        sleep=lambda _: None,
        waiting=lambda chunk, needed, free: told.append((chunk.number, needed, free)),
        planned=lambda chunk, hashes, p: planned.append(chunk.number),
        chunk_done=lambda done: finished.append(done.chunk.number),
    )
    assert [names(chunk) for chunk in run.chunks] == [
        ["a.jpg"],
        ["b.jpg"],
        ["trip/c.jpg", "trip/d.txt"],
    ]
    assert told == [(1, 40 + scanner.FREE_SPACE_HEADROOM, 10)]
    assert planned == finished == [1, 2, 3]
    assert not run.interrupted
    assert not run.failures
    assert [result.rel_path for result in run.archived] == ["a.jpg", "b.jpg", "trip/d.txt"]
    assert run.archived_bytes == 85
    outcomes = {result.rel_path: result.outcome for result in run.results}
    # A duplicate of a file archived by an earlier chunk is recorded as an alias.
    assert outcomes["trip/c.jpg"] is archive.Outcome.ALIAS
    batches = {done.result.batch_id for done in run.done}
    assert len(batches) == 3
    manifests = s3.list_objects_v2(Bucket=BUCKET, Prefix="_manifests/")["Contents"]
    assert len(manifests) == 3
    assert {entry.file.rel_path for entry in run.hashes.hashed} == {
        "a.jpg",
        "b.jpg",
        "trip/c.jpg",
        "trip/d.txt",
    }
    with catalog.open_catalog(app_dir) as cat:
        assert cat.object_count() == 3
    assert snapshot(folder) == before


def test_rerun_reads_only_what_is_left(
    tmp_path: Path, s3: Any, app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "photos"
    chunked_folder(folder, monkeypatch)
    run_chunks(folder, s3, app_dir, disk_usage=lambda _: 10 * GB)
    write(folder / "new.jpg", b"N" * 10)
    with catalog.open_catalog(app_dir) as cat:
        parts = chunks.split(
            scanner.scan(folder).files, 50, collection="photos", archive_catalog=cat, bucket=BUCKET
        )
    assert [entry.rel_path for entry in parts.known] == [
        "a.jpg",
        "b.jpg",
        "trip/c.jpg",
        "trip/d.txt",
    ]
    assert [names(chunk) for chunk in parts.chunks] == [["new.jpg"]]


def test_stop_before_a_chunk(
    tmp_path: Path, s3: Any, app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "photos"
    chunked_folder(folder, monkeypatch)
    calls = iter([False, False, True])
    run = run_chunks(folder, s3, app_dir, disk_usage=lambda _: 10 * GB, stop=lambda: next(calls))
    assert run.interrupted
    assert [done.chunk.number for done in run.done] == [1]
    assert [chunk.number for chunk in run.not_started] == [2, 3]


def test_ctrl_c_while_waiting(
    tmp_path: Path, s3: Any, app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "photos"
    chunked_folder(folder, monkeypatch)
    room = iter([10 * GB, 10 * GB])

    def full(_: Path) -> int:
        return next(room, 0)

    def ctrl_c(_: float) -> None:
        raise KeyboardInterrupt

    run = run_chunks(folder, s3, app_dir, disk_usage=full, sleep=ctrl_c)
    assert run.interrupted
    assert [done.chunk.number for done in run.done] == [1]
    assert len(run.not_started) == 2
    assert (folder / "b.jpg").read_bytes() == b"B" * 40


def test_space_taken_between_check_and_hashing(
    tmp_path: Path, s3: Any, app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"A" * 40)
    cloud_only_size(monkeypatch, 40)
    # Fits at the check, then is full when hashing starts, then fits again.
    room = iter([10 * GB, 0, 10 * GB, 10 * GB])
    sleeps: list[float] = []
    run = run_chunks(
        folder, s3, app_dir, disk_usage=lambda _: next(room), sleep=sleeps.append, poll=2
    )
    assert not run.interrupted
    assert [result.rel_path for result in run.archived] == ["a.jpg"]
    assert sleeps == [2]


def test_a_stopped_chunk_ends_the_run(
    tmp_path: Path, s3: Any, app_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "photos"
    chunked_folder(folder, monkeypatch)

    def stop_in_the_first_chunk(result: archive.FileResult) -> None:
        raise KeyboardInterrupt

    run = run_chunks(
        folder, s3, app_dir, disk_usage=lambda _: 10 * GB, progress=stop_in_the_first_chunk
    )
    assert run.interrupted
    assert len(run.done) == 1
    assert run.done[0].result.interrupted
