# SPDX-License-Identifier: Apache-2.0
"""`icedepot archive FOLDER --chunked`: specs/command-line and specs/chunked-archive.

moto and temporary folders only. Cloud-only files are faked by size.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import (
    archive_delete,
    auth,
    catalog,
    chunks,
    marker,
    rules,
    scanner,
    status,
    sync,
)
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

runner = CliRunner()
GB = 10**9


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


def overview_for(session: boto3.Session) -> Callable[[], status.Overview]:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    found = status.Overview(connection, fakes.all_ok())
    return lambda: found


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Three cloud-only files of 40 bytes and one local file; a "GB" of 10 bytes, so
    ``--chunk-size 5`` makes chunks of 50 bytes to download."""
    root = tmp_path / "iCloud"
    write(root / "a.jpg", b"A" * 40)
    write(root / "b.jpg", b"B" * 40)
    write(root / "trip" / "c.jpg", b"C" * 40)
    write(root / "trip" / "notes.txt", b"local")
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: st.st_size == 40)
    monkeypatch.setattr(chunks, "GB", 10)
    return root


def files_of(root: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def run(
    root: Path,
    session: boto3.Session | None,
    *,
    dry_run: bool = False,
    free: Callable[[Path], int] = lambda _: 10 * GB,
    sleep: Callable[[float], None] = lambda _: None,
    **extra: Any,
) -> int:
    overview = overview_for(session) if session is not None else status.overview
    return cli.run_archive(
        root,
        dry_run,
        None,
        [],
        disk_usage=free,
        yes=True,
        overview=overview,
        chunk_gb=5,
        sleep=sleep,
        **extra,
    )


def test_dry_run_reads_no_file(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(scanner, "sha256_of", lambda *_: pytest.fail("a file was read"))
    assert run(folder, None, dry_run=True) == 0
    out = capsys.readouterr().out
    assert "Chunked mode: 4 files to read, 125 bytes, in 3 chunks of at most 50 bytes" in out
    assert "(120 bytes to download in all)." in out
    assert "  Chunk 1: 1 file, 40 bytes, 40 bytes to download." in out
    assert "  Chunk 3: 2 files, 45 bytes, 40 bytes to download." in out
    assert "counts every file still to read as uploaded" in out
    assert "Dry run: no file was read, nothing was uploaded and nothing was changed." in out
    assert not catalog.catalog_path().exists()


def test_chunked_archive_waits_for_space(
    folder: Path, session: boto3.Session, capsys: pytest.CaptureFixture[str]
) -> None:
    before = files_of(folder)
    room = iter([10 * GB, 10 * GB, 10, 10, 10 * GB])
    sleeps: list[float] = []
    code = run(folder, session, free=lambda _: next(room, 10 * GB), sleep=sleeps.append)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "Chunk 1 of 3: 1 file read and hashed, 1 file to upload (40 bytes)." in out
    assert "Waiting for free space: chunk 2 of 3 needs 1.0 GB free" in out
    assert "the disk has 10 bytes free." in out
    assert "Safe to delete so far: 1 file, 40 bytes." in out
    assert "  a.jpg" in out
    assert "Remove Download" in out
    assert "IceDepot never removes files itself." in out
    assert sleeps == [chunks.POLL_SECONDS, chunks.POLL_SECONDS]
    assert "Chunk 3 of 3: 2 files read and hashed, 2 files to upload (45 bytes)." in out
    assert "Chunks done: 3 of 3. Archived and verified in all: 4 files, 125 bytes." in out
    assert "Safe to delete (archived, verified and unchanged): 4 files, 125 bytes." in out
    assert f"The whole folder {folder} is safe to delete." in out
    assert out.count("Catalog snapshot saved") >= 1
    assert out.rstrip().endswith("IceDepot only read them.")
    assert (
        len(session.client("s3").list_objects_v2(Bucket=BUCKET, Prefix="_manifests/")["Contents"])
        == 3
    )
    assert files_of(folder) == before


def test_second_run_reads_nothing_again(
    folder: Path,
    session: boto3.Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert run(folder, session) == 0
    capsys.readouterr()
    monkeypatch.setattr(scanner, "sha256_of", lambda *_: pytest.fail("a file was read"))
    assert run(folder, session) == 0
    out = capsys.readouterr().out
    assert (
        "Already archived, not read again (same size and modified time as recorded): 4 files" in out
    )
    assert "Nothing to read: every file is already archived or listed above." in out
    assert f"The whole folder {folder} is safe to delete." in out


def test_ctrl_c_while_waiting(
    folder: Path, session: boto3.Session, capsys: pytest.CaptureFixture[str]
) -> None:
    room = iter([10 * GB, 10 * GB])

    def ctrl_c(_: float) -> None:
        raise KeyboardInterrupt

    code = run(folder, session, free=lambda _: next(room, 0), sleep=ctrl_c)
    out = capsys.readouterr().out
    assert code == 130, out
    assert "Chunks done: 1 of 3." in out
    assert "Not read yet, because the run stopped first: 3 files in 2 chunks." in out
    assert "Run the same command again to carry on" in out
    with catalog.open_read_only() as cat:
        assert cat.object_count() == 1


def test_chunked_question(
    folder: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(status, "overview", overview_for(session))
    result = runner.invoke(cli.app, ["archive", str(folder), "--chunk-size", "5"], input="n\n")
    assert result.exit_code == 1
    assert f"Archive up to 4 files (125 bytes) to Deep Archive in the bucket {BUCKET}" in (
        result.output
    )
    assert "one chunk at a time (3 chunks)?" in result.output
    assert "Estimated cost, at most:" in result.output
    assert "Nothing was read or uploaded, and nothing was changed." in result.output
    with catalog.open_read_only() as cat:
        assert cat.object_count() == 0


def test_chunked_option_uses_the_default_size(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake(*args: object, **kwargs: object) -> int:
        seen.update(kwargs)
        return 0

    monkeypatch.setattr(cli, "run_archive", fake)
    assert runner.invoke(cli.app, ["archive", str(folder), "--chunked"]).exit_code == 0
    assert seen["chunk_gb"] == chunks.DEFAULT_CHUNK_GB
    assert runner.invoke(cli.app, ["archive", str(folder), "--chunk-size", "2"]).exit_code == 0
    assert seen["chunk_gb"] == 2
    assert runner.invoke(cli.app, ["archive", str(folder)]).exit_code == 0
    assert seen["chunk_gb"] is None


@pytest.mark.parametrize("size", ["0.5", "5000"])
def test_chunk_size_out_of_range(folder: Path, size: str) -> None:
    result = runner.invoke(cli.app, ["archive", str(folder), "--chunk-size", size])
    assert result.exit_code == 2


def test_not_enough_space_points_to_chunked_mode(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scanner, "free_bytes", lambda _: 5 * 10**8)
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 1
    assert "add --chunked" in result.output


def test_a_lost_lock_stops_while_waiting_for_space(
    folder: Path,
    session: boto3.Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    held: list[marker.Held] = []
    take = marker.acquire

    def taking(*args: Any, **options: Any) -> marker.Held:
        held.append(take(*args, **options))
        return held[-1]

    monkeypatch.setattr(marker, "acquire", taking)

    def asleep(_seconds: float) -> None:
        held[-1].lost = True  # another computer took it over meanwhile

    assert run(folder, session, free=lambda _: 0, sleep=asleep) == 1
    text = capsys.readouterr()
    assert marker.LOST_LOCK in text.err
    assert "Chunks done: 0 of 3." in text.out


def test_the_list_before_the_first_chunk_knows_what_another_computer_deleted(
    folder: Path,
    tmp_path: Path,
    session: boto3.Session,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second run waits for its answer while the other computer deletes what the first did."""
    s3, two = session.client("s3"), tmp_path / "two"
    assert run(folder, session) == 0
    write(folder / "new.jpg", b"n" * 40)
    sync.sync(s3, BUCKET, folder=two)
    real = cli._take_lock

    def delete_first(*args: Any) -> Any:
        monkeypatch.setattr(cli, "_take_lock", real)
        held = marker.acquire(s3, BUCKET, device="two")
        with catalog.open_catalog(two) as cat:
            keys = [item.key for item in cat.all_objects()]
            wanted = archive_delete.plan(cat, BUCKET, keys)
            archive_delete.delete(wanted, s3=s3, admin_s3=s3, cat=cat, confirmed=True)
        saved = sync.save_under_lock(s3, BUCKET, held, folder=two).saved
        held.release(sync.catalog_info(held, saved))
        return real(*args)

    monkeypatch.setattr(cli, "_take_lock", delete_first)
    capsys.readouterr()
    room = iter([10, 10 * GB])
    run(folder, session, free=lambda _: next(room, 10 * GB), sleep=lambda _: None)
    waited = capsys.readouterr().out.split("Waiting for free space")[1].split("Chunk 1 of")[0]
    assert "a.jpg" not in waited
    assert "Safe to delete so far" not in waited


def test_the_list_so_far_goes_by_the_rules(folder: Path, session: boto3.Session) -> None:
    """It says what to delete now: a file left out was not read, so it is not on it."""
    assert run(folder, session) == 0
    leave_out = rules.checked(["a.*"])
    found = cli._safe_so_far(folder, folder.name, leave_out, [], BUCKET)
    assert found is not None and not found.whole_folder
    assert [item.rel_path for item in found.safe] == ["b.jpg", "trip/c.jpg", "trip/notes.txt"]
