# SPDX-License-Identifier: Apache-2.0
"""`icedepot archive FOLDER` (uploading): specs/command-line. moto and temporary folders only."""

from __future__ import annotations

import builtins
import io
import os
import pathlib
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
import typer
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import (
    archive_delete,
    auth,
    catalog,
    config,
    cost,
    health,
    marker,
    pacing,
    preview_cache,
    rules,
    scanner,
    status,
    storage,
    sync,
)
from tests import fakes
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

runner = CliRunner()


def write(path: Path, content: bytes = b"x") -> None:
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
    monkeypatch: pytest.MonkeyPatch,
    session: boto3.Session,
    results: list[health.Result] | None = None,
) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, REGION, identity, session=session)
    overview = status.Overview(connection, fakes.all_ok() if results is None else results)
    monkeypatch.setattr(status, "overview", lambda: overview)


def archive(folder: Path, *args: str, answer: str | None = None) -> Any:
    return runner.invoke(cli.app, ["archive", str(folder), *args], input=answer)


def no_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> None:
        pytest.fail("a file was read")

    monkeypatch.setattr(builtins, "open", fail)
    monkeypatch.setattr(pathlib.Path, "open", fail)
    monkeypatch.setattr(scanner, "scan", fail)


def test_first_archive(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    write(folder / "trip" / "b.jpg", b"0123456789")
    write(folder / "c.jpg", b"abc")
    result = archive(folder, answer="y\n")
    assert result.exit_code == 0, result.output
    assert f"Upload 2 files (13 bytes) to Deep Archive in the bucket {BUCKET}?" in result.output
    assert f"Cost estimate (US East (N. Virginia), {REGION};" in result.output
    assert "Estimated cost: under $0.01 once, then under $0.01 a month." in result.output
    assert result.output.index("Estimated cost") < result.output.index("at least 180 days")
    assert "[1/3] a.jpg: uploaded and verified" in result.output
    assert "[2/3] c.jpg: uploaded and verified" in result.output
    assert "[3/3] trip/b.jpg: recorded as another path of an archived file" in result.output
    assert "Archived and verified: 2 files, 13 bytes." in result.output
    assert "Recorded as other paths of archived files: 1 file." in result.output
    assert "Manifest written: _manifests/" in result.output
    assert "Safe to delete (archived, verified and unchanged): 3 files, 23 bytes." in result.output
    assert f"The whole folder {folder} is safe to delete." in result.output
    assert "IceDepot did not delete anything" in result.output
    assert result.output.index("Archived and verified") < result.output.index("Safe to delete")
    assert result.output.rstrip().endswith("IceDepot only read them.")
    s3 = session.client("s3")
    head = s3.head_object(Bucket=BUCKET, Key="data/2019/a.jpg")
    assert head["StorageClass"] == "DEEP_ARCHIVE"
    with catalog.open_read_only() as cat:
        assert cat.object_count() == 2


def test_nothing_to_do(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    assert archive(folder, "--yes").exit_code == 0
    result = archive(folder)
    assert result.exit_code == 0, result.output
    assert "Nothing to upload" in result.output
    assert f"The whole folder {folder} is safe to delete." in result.output
    assert result.output.rstrip().endswith("IceDepot only read them.")
    assert "?" not in result.output.split("Nothing to upload")[0].splitlines()[-1]


def test_yes_skips_the_question(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = archive(folder, "--yes")
    assert result.exit_code == 0, result.output
    assert "Upload 1 file" not in result.output
    assert "Archived and verified: 1 file, 3 bytes." in result.output


@pytest.mark.parametrize("answer", ["n\n", ""])
def test_user_says_no(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = archive(folder, answer=answer)
    assert result.exit_code == 1
    assert "Nothing was uploaded and nothing was changed." in result.output
    assert storage.head(session.client("s3"), BUCKET, "data/2019/a.jpg") is None
    assert not catalog.catalog_path().exists()


def test_only_duplicates_asks_to_record(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    assert archive(folder, "--yes").exit_code == 0
    write(folder / "copy.jpg", b"one")
    result = archive(folder, answer="y\n")
    assert result.exit_code == 0, result.output
    assert "Record the duplicates listed above" in result.output
    assert "Recorded as other paths of archived files: 1 file." in result.output


def test_not_signed_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview(auth.SignIn.NOT_SIGNED_IN))
    write(tmp_path / "a.jpg")
    no_reads(monkeypatch)
    result = archive(tmp_path)
    assert result.exit_code == 1
    assert "Not signed in to AWS." in result.output
    assert "aws login" in result.output
    assert "Nothing was read or uploaded." in result.output


def test_setup_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        status, "overview", fakes.overview(auth.SignIn.SETUP_MISSING, detail="AccessDenied")
    )
    write(tmp_path / "a.jpg")
    no_reads(monkeypatch)
    result = archive(tmp_path)
    assert result.exit_code == 1
    assert "setup is not done" in result.output
    assert "AccessDenied" in result.output


def test_bucket_problem(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session, fakes.one_problem())
    write(tmp_path / "a.jpg")
    no_reads(monkeypatch)
    result = archive(tmp_path)
    assert result.exit_code == 1
    assert "has a problem" in result.output
    assert "Public access is blocked: Turn on all four Block Public Access settings." in (
        result.output
    )
    assert "Lifecycle" not in result.output


def test_a_changed_file(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"before")
    write(folder / "b.jpg", b"stable")
    real_hash = scanner.hash_files

    def hash_then_edit(*args: Any, **kwargs: Any) -> scanner.HashResult:
        hashes = real_hash(*args, **kwargs)
        write(folder / "a.jpg", b"edited after hashing")
        return hashes

    monkeypatch.setattr(scanner, "hash_files", hash_then_edit)
    result = archive(folder, "--yes")
    assert result.exit_code == 1
    assert "Archived and verified: 1 file, 6 bytes." in result.output
    assert "Not archived, left in place: archive again later (1):" in result.output
    assert "a.jpg: changed since it was hashed, not archived" in result.output
    assert "Not safe to delete: keep these (1):\n  a.jpg: not archived" in result.output
    assert "Files safe to delete, outside those folders (1):\n  b.jpg" in result.output
    assert (folder / "a.jpg").read_bytes() == b"edited after hashing"


def test_files_not_hashed_make_the_run_fail(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    real_one = scanner._hash_one

    def unreadable_b(item: scanner.ScannedFile, hashes: scanner.HashResult, *rest: Any) -> None:
        if item.rel_path == "b.jpg":
            hashes.unreadable.append(scanner.Problem("b.jpg", "Permission denied"))
            return
        real_one(item, hashes, *rest)

    monkeypatch.setattr(scanner, "_hash_one", unreadable_b)
    result = archive(folder, "--yes")
    assert result.exit_code == 1
    assert "b.jpg: Permission denied" in result.output
    # Run again: a.jpg is archived, b.jpg still cannot be read.
    result = archive(folder, "--yes")
    assert result.exit_code == 1
    assert "Nothing to upload" in result.output


def test_manifest_failure(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)

    def refuse(*_: Any, **__: Any) -> str:
        raise storage.StorageError("S3 refused the request (AccessDenied)")

    monkeypatch.setattr(storage, "put_manifest", refuse)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    result = archive(folder, "--yes")
    assert result.exit_code == 1
    assert "The batch manifest was not written: S3 refused the request (AccessDenied)." in (
        result.output
    )


def test_renamed_files_are_listed(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    session.client("s3").put_object(Bucket=BUCKET, Key="data/2019/a.jpg", Body=b"other")
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"mine")
    result = archive(folder, "--yes")
    assert result.exit_code == 0, result.output
    assert "a.jpg: uploaded and verified (stored as data/2019/a (2).jpg)" in result.output
    assert "a.jpg -> data/2019/a (2).jpg" in result.output


def test_archive_has_a_yes_option() -> None:
    # Read the option list, not the rendered help, which CI colours and splits.
    command = typer.main.get_command(cli.app).commands["archive"]  # type: ignore[attr-defined]
    options = {opt for param in command.params for opt in param.opts}
    assert "--yes" in options


def test_ctrl_c_stops_cleanly(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    write(folder / "b.jpg", b"two")
    real_progress = cli._print_progress

    def stop_after_first(total: int) -> Any:
        show = real_progress(total)

        def progress(result: Any) -> None:
            show(result)
            raise KeyboardInterrupt

        return progress

    monkeypatch.setattr(cli, "_print_progress", stop_after_first)
    result = archive(folder, "--yes")
    assert result.exit_code == 130
    assert "Archived and verified: 1 file, 3 bytes." in result.output
    assert "Stopped before the end. Run the same command again" in result.output
    monkeypatch.setattr(cli, "_print_progress", real_progress)
    again = archive(folder, "--yes")
    assert again.exit_code == 0, again.output
    assert "[1/1] b.jpg: uploaded and verified" in again.output


def test_archive_with_a_note(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    note = tmp_path / "where.txt"
    result = archive(folder, "--yes", "--note", str(note))
    assert result.exit_code == 0, result.output
    assert f"Note written: {note} (1 file listed)." in result.output
    text = note.read_text(encoding="utf-8")
    assert f"Bucket: {BUCKET}" in text
    assert "a.jpg -> data/2019/a.jpg" in text


def test_archive_note_path_taken(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    note = tmp_path / "where.txt"
    write(note, b"keep me")
    with pytest.MonkeyPatch.context() as reads:
        no_reads(reads)
        result = archive(folder, "--yes", "--note", str(note))
    assert result.exit_code == 1
    assert "already exists" in result.output
    assert "Nothing was read." in result.output
    assert note.read_bytes() == b"keep me"
    with catalog.open_read_only() as cat:
        assert cat.object_count() == 0


def test_archive_note_taken_during_the_run(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    note = tmp_path / "where.txt"
    real_hash = scanner.hash_files

    def hash_then_take(*args: Any, **kwargs: Any) -> scanner.HashResult:
        hashes = real_hash(*args, **kwargs)
        write(note, b"keep me")
        return hashes

    monkeypatch.setattr(scanner, "hash_files", hash_then_take)
    result = archive(folder, "--yes", "--note", str(note))
    assert result.exit_code == 1
    assert "Archived and verified: 1 file" in result.output
    assert "The whole folder" in result.output
    assert "the note was not written" in result.output
    assert note.read_bytes() == b"keep me"


def test_archive_note_inside_the_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    no_reads(monkeypatch)
    result = archive(folder, "--yes", "--note", str(folder / "where.txt"))
    assert result.exit_code == 1
    assert "inside" in result.output
    assert not (folder / "where.txt").exists()


def test_touched_file_confirmed_by_a_run(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    path = write_and_return(folder / "a.jpg", b"one")
    assert archive(folder, "--yes").exit_code == 0
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    report_before = runner.invoke(cli.app, ["report", str(folder)])
    assert "a.jpg: changed since it was archived" in report_before.output
    again = archive(folder)
    assert again.exit_code == 0, again.output
    assert "Nothing to upload" in again.output
    assert "The whole folder" in again.output
    report_after = runner.invoke(cli.app, ["report", str(folder)])
    assert "The whole folder" in report_after.output


def test_report_fails_after_the_uploads(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    real_scan = scanner.scan
    calls = 0

    def unplugged(*args: Any, **kwargs: Any) -> scanner.ScanResult:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise scanner.ScanError("the drive was unplugged")
        return real_scan(*args, **kwargs)

    monkeypatch.setattr(scanner, "scan", unplugged)
    result = archive(folder, "--yes")
    assert result.exit_code == 1
    assert "Archived and verified: 1 file" in result.output
    assert "the safe-to-delete report could not be made" in result.output
    assert result.output.rstrip().endswith("IceDepot only read them.")


def test_note_with_dry_run_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    no_reads(monkeypatch)
    result = archive(folder, "--dry-run", "--note", str(tmp_path / "where.txt"))
    assert result.exit_code == 1
    assert "--note cannot be used with --dry-run" in result.output
    assert not (tmp_path / "where.txt").exists()


def write_and_return(path: Path, content: bytes) -> Path:
    write(path, content)
    return path


def test_question_without_an_estimate(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)

    def broken(region: str) -> None:
        raise cost.PriceError("prices.json cannot be read: test.")

    monkeypatch.setattr(cost, "prices_for", broken)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    result = archive(folder, answer="n\n")
    assert "Cost estimate not available: prices.json cannot be read: test." in result.output
    assert "? Cost estimate not available. Deep Archive bills each file" in result.output
    assert result.exit_code != 0


def test_estimate_uses_the_signed_in_region(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    identity = auth.Identity(ACCOUNT, f"arn:aws:sts::{ACCOUNT}:assumed-role/IceDepotUser/icedepot")
    connection = auth.Connection(auth.SignIn.READY, "ap-southeast-2", identity, session=session)
    sydney = session.client("s3", region_name="ap-southeast-2")
    sydney.create_bucket(
        Bucket=f"icedepot-{ACCOUNT}-ap-southeast-2",
        CreateBucketConfiguration={"LocationConstraint": "ap-southeast-2"},
    )
    overview = status.Overview(connection, fakes.all_ok())
    monkeypatch.setattr(status, "overview", lambda: overview)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    result = archive(folder, answer="n\n")
    assert "Cost estimate (Asia Pacific (Sydney), ap-southeast-2;" in result.output


def test_thumbnails_in_the_summary(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.media_fixtures import photo

    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    photo(folder / "a.jpg")
    write(folder / "broken.jpg", b"not a picture")
    result = archive(folder, "--yes")
    assert result.exit_code == 0, result.output
    assert result.output.count("Thumbnails made: 1.") == 1
    assert result.output.count("Archived without a thumbnail (1):") == 1
    assert "broken.jpg: the picture cannot be read" in result.output
    assert cli.LIMITATIONS_HINT not in result.output


def test_missing_previews_point_to_the_limitations(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from icedepot.core import media

    ready(monkeypatch, session)
    monkeypatch.setattr(media, "default_tools", lambda: media.Tools(system="linux"))
    folder = tmp_path / "2019"
    write(folder / "clip.mp4", b"not really a video")
    result = archive(folder, "--yes")
    assert result.exit_code == 0, result.output
    assert f"clip.mp4: {media.NO_FFMPEG}" in result.output
    assert result.output.count(cli.LIMITATIONS_HINT) == 1


# --- Previews -----------------------------------------------------------------


def archive_photo_and_video(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch, *args: str
) -> Any:
    from tests.media_fixtures import photo, video

    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    photo(folder / "a.jpg")
    video(folder / "clip.mp4", (320, 240), 1)
    return archive(folder, "--yes", *args)


def test_previews_in_the_estimate_and_summary(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = archive_photo_and_video(tmp_path, session, monkeypatch)
    assert result.exit_code == 0, result.output
    assert "Includes 2 previews (512 px photos, 5-second video clips)" in result.output
    assert "Previews made: 2." in result.output
    assert "Archived without a preview" not in result.output


def test_no_clips_option(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = archive_photo_and_video(tmp_path, session, monkeypatch, "--no-clips")
    assert result.exit_code == 0, result.output
    assert "Includes 1 preview " in result.output
    assert "Previews made: 1." in result.output


def test_larger_preview_options(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = archive_photo_and_video(
        tmp_path, session, monkeypatch, "--preview-size", "1024", "--clip-length", "10"
    )
    assert result.exit_code == 0, result.output
    assert "Includes 2 previews (1024 px photos, 10-second video clips)" in result.output
    assert "Previews made: 2." in result.output


@pytest.mark.parametrize("args", [("--preview-size", "1600"), ("--clip-length", "30")])
def test_sizes_not_offered_are_refused(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch, args: tuple[str, str]
) -> None:
    result = archive_photo_and_video(tmp_path, session, monkeypatch, *args)
    assert result.exit_code == 2
    assert "Cost estimate" not in result.output


def test_no_previews_option(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = archive_photo_and_video(tmp_path, session, monkeypatch, "--no-previews", "--no-clips")
    assert result.exit_code == 0, result.output
    assert "Includes 0 previews" not in result.output
    assert " px photos" not in result.output
    assert "Previews made: 0." in result.output


def preview(*args: str) -> Any:
    return runner.invoke(cli.app, ["preview", *args])


def test_preview_command_fetches_the_clip_then_uses_the_cache(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert archive_photo_and_video(tmp_path, session, monkeypatch).exit_code == 0
    result = preview("data/2019/clip.mp4")
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Preview (clip480-5s) of data/2019/clip.mp4: ")
    local = Path(result.output.split(": ", 1)[1].strip())
    assert local.suffix == ".mp4"
    assert local.read_bytes()[4:8] == b"ftyp"

    asked: list[int] = []
    signed_out = status.Overview(auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION, None), [])

    def not_signed_in() -> status.Overview:
        asked.append(1)
        return signed_out

    monkeypatch.setattr(status, "overview", not_signed_in)
    again = preview("data/2019/clip.mp4", "--output", str(tmp_path / "copy.mp4"))
    assert again.exit_code == 0, again.output
    assert (tmp_path / "copy.mp4").read_bytes() == local.read_bytes()
    assert asked == []  # the cache answered without signing in
    photo_result = preview("data/2019/a.jpg")
    assert photo_result.exit_code == 1  # not cached yet and not signed in
    assert "the preview is not saved locally" in photo_result.output
    assert asked == [1]


def test_preview_command_keeps_the_limit_after_a_download(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert archive_photo_and_video(tmp_path, session, monkeypatch).exit_code == 0
    monkeypatch.setattr(preview_cache, "limit_bytes", lambda: 1)
    old = preview_cache.cache_root() / "ab" / ("ab" * 32) / "s256.webp"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"seen long ago")
    os.utime(old, (1e9, 1e9))
    result = preview("data/2019/a.jpg")
    assert result.exit_code == 0, result.output
    assert not old.exists()
    assert Path(result.output.split(": ", 1)[1].strip()).exists()  # the one just shown stays


def test_preview_command_never_replaces_a_file(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert archive_photo_and_video(tmp_path, session, monkeypatch).exit_code == 0
    taken = tmp_path / "taken.webp"
    taken.write_bytes(b"mine")
    result = preview("data/2019/a.jpg", "--output", str(taken))
    assert result.exit_code == 1
    assert "never replaces a file" in result.output
    assert taken.read_bytes() == b"mine"


def test_preview_of_an_unknown_file(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert archive_photo_and_video(tmp_path, session, monkeypatch).exit_code == 0
    result = preview("data/2019/nothing.jpg")
    assert result.exit_code == 1
    assert "not in the catalog" in result.output


def test_nothing_to_do_still_finishes_a_closed_run(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    assert archive(folder, "--yes").exit_code == 0
    # Make the run look as if the program had been closed before its last step.
    with catalog.open_read_only() as cat:
        [batch_id] = cat.batch_ids()
    s3 = session.client("s3")
    s3.delete_object(Bucket=BUCKET, Key=storage.manifest_key(batch_id))  # test setup only
    with sqlite3.connect(catalog.catalog_path()) as db:
        db.execute("UPDATE batches SET finished_at = NULL, report = NULL")

    result = archive(folder)

    assert result.exit_code == 0, result.output
    assert "Nothing to upload" in result.output
    assert "Finished the records of 1 earlier run that stopped before the end" in result.output
    s3.head_object(Bucket=BUCKET, Key=storage.manifest_key(batch_id))
    with catalog.open_read_only() as cat:
        assert cat.unfinished_batches(BUCKET) == []
        assert cat.ended_early(BUCKET) == []  # nor does the first page remind of it


def test_photos_deleted_on_another_computer_meanwhile_are_not_called_safe(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other computer deletes while this one waits for the answer to its question."""
    ready(monkeypatch, session)
    s3, two = session.client("s3"), tmp_path / "two"
    write(tmp_path / "family" / "a.jpg", b"same")
    write(tmp_path / "work" / "a.jpg", b"same")
    write(tmp_path / "work" / "new.txt", b"new")
    assert archive(tmp_path / "family", "--yes").exit_code == 0
    sync.sync(s3, BUCKET, folder=two)
    real = cli._take_lock

    def delete_first(*args: Any) -> Any:
        monkeypatch.setattr(cli, "_take_lock", real)
        held = marker.acquire(s3, BUCKET, device="two")
        with catalog.open_catalog(two) as cat:
            wanted = archive_delete.plan(cat, BUCKET, ["data/family/a.jpg"])
            archive_delete.delete(wanted, s3=s3, admin_s3=s3, cat=cat, confirmed=True)
        saved = sync.save_under_lock(s3, BUCKET, held, folder=two).saved
        held.release(sync.catalog_info(held, saved))
        return real(*args)

    monkeypatch.setattr(cli, "_take_lock", delete_first)
    result = archive(tmp_path / "work", "--yes")
    assert "Another computer saved a newer catalog" in result.output
    safe, keep = result.output.split("Not safe to delete: keep these")
    assert "a.jpg" in keep.split("Your local files")[0]
    assert "The whole folder" not in safe


@pytest.mark.parametrize("why", ["refused", "locked"])
def test_a_report_without_a_saved_catalog_says_what_it_can_miss(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    ready(monkeypatch, session)
    write(tmp_path / "work" / "a.jpg")
    assert archive(tmp_path / "work", "--yes").exit_code == 0

    def refuse(*_: object, **__: object) -> Any:
        if why == "locked":
            raise marker.MarkerError("S3 refused the request")
        raise sync.SyncError("S3 refused the request")

    if why == "locked":
        monkeypatch.setattr(cli.marker, "acquire", refuse)
    else:
        monkeypatch.setattr(sync, "save_under_lock", refuse)
    output = archive(tmp_path / "work").output
    assert "A file deleted from the archive on another computer since then" in output


def test_speed_limit_option(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """specs/command-line, "Speed limit and pause on the command line"."""
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    limits: list[float | None] = []
    real = cli.archive.carry_out

    def watch(*args: Any, **kwargs: Any) -> Any:
        limits.append(kwargs["pacer"].mbit)
        return real(*args, **kwargs)

    monkeypatch.setattr(cli.archive, "carry_out", watch)
    result = archive(folder, "--yes", "--speed-limit", "2.5")
    assert result.exit_code == 0, result.output
    assert "Upload speed limited to 2.5 Mbit/s." in result.output
    assert "[1/1] a.jpg: uploaded and verified" in result.output
    assert limits == [2.5]
    # Not a terminal: no Enter hint.
    assert "Press Enter to pause" not in result.output


@pytest.mark.parametrize("value", ["0", "20000", "fast"])
def test_speed_limit_out_of_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"one")
    no_reads(monkeypatch)
    result = archive(folder, "--yes", "--speed-limit", value)
    assert result.exit_code == 2  # a usage error, before any file is read


def test_speed_limit_option_range() -> None:
    # Read the option, not the rendered error, which CI colours and splits.
    command = typer.main.get_command(cli.app).commands["archive"]  # type: ignore[attr-defined]
    option = next(p for p in command.params if "--speed-limit" in p.opts)
    assert (option.min, option.max) == (pacing.MIN_MBIT, pacing.MAX_MBIT)


def test_enter_pauses_and_resumes(capsys: pytest.CaptureFixture[str]) -> None:
    pacer = pacing.Pacer()
    finished = threading.Event()
    cli._pause_on_enter(pacer, io.StringIO("\n"), finished)
    assert pacer.paused
    cli._pause_on_enter(pacer, io.StringIO("\n"), finished)
    assert not pacer.paused
    finished.set()
    cli._pause_on_enter(pacer, io.StringIO("\n"), finished)
    assert not pacer.paused  # the run is over: Enter does nothing
    out = capsys.readouterr().out
    assert "Paused after the current file or part. Press Enter to carry on" in out
    assert "Carrying on." in out


def test_enter_hint_when_listening(capsys: pytest.CaptureFixture[str]) -> None:
    pacer = pacing.Pacer()
    finished = cli._start_pause_keys(pacer, io.StringIO(""))
    finished.set()
    assert "Press Enter to pause the uploads and Enter again to carry on." in (
        capsys.readouterr().out
    )


def test_archive_two_files_then_their_folder(
    tmp_path: Path, session: boto3.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        write(folder / name, name.encode())
    chosen = [str(folder / "a.jpg"), str(folder / "c.jpg")]
    result = runner.invoke(cli.app, ["archive", *chosen, "--yes"])
    assert result.exit_code == 0, result.output
    assert "Archived and verified: 2 files, 10 bytes." in result.output
    assert "The whole folder" not in result.output  # b.jpg is only on this computer
    assert "b.jpg" not in result.output
    objects = session.client("s3").list_objects_v2(Bucket=BUCKET, Prefix="data/")["Contents"]
    assert [item["Key"] for item in objects] == ["data/2019/a.jpg", "data/2019/c.jpg"]
    whole = archive(folder, "--yes")
    assert "Already archived: 2 files." in whole.output
    assert f"The whole folder {folder} is safe to delete." in whole.output


def test_archive_files_refusals(tmp_path: Path) -> None:
    write(tmp_path / "2019" / "a.jpg")
    write(tmp_path / "2020" / "b.jpg")
    apart = [str(tmp_path / "2019" / "a.jpg"), str(tmp_path / "2020" / "b.jpg")]
    result = runner.invoke(cli.app, ["archive", *apart])
    assert result.exit_code == 1
    assert "different folders" in result.output
    result = runner.invoke(cli.app, ["archive", apart[0], "--chunked"])
    assert result.exit_code == 1
    assert "works on a folder" in result.output


def test_the_report_goes_by_the_rules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, session: boto3.Session
) -> None:
    ready(monkeypatch, session)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    write(folder / "a.bak", b"01234")
    assert archive(folder, "--yes").exit_code == 0
    config.save(config.Settings(leave_out=rules.checked(["*.bak"])))
    result = archive(folder, "--yes")
    assert result.exit_code == 0, result.output
    assert "The whole folder" not in result.output
    assert "a.bak: left out by your rules" in result.output
    # The catalog alone compares size and date, for every file.
    result = runner.invoke(cli.app, ["report", str(folder), "--offline"])
    assert "Checked 2 files" in result.output
    assert "The whole folder" in result.output
