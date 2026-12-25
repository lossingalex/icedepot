# SPDX-License-Identifier: Apache-2.0
"""`icedepot archive --dry-run`: specs/command-line. Temporary folders only, no AWS call."""

import builtins
import hashlib
import pathlib
import sqlite3
from pathlib import Path

import boto3
import botocore.session
import pytest
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, config, plan, rules, scanner
from tests.s3_checksums import BUCKET

runner = CliRunner()


def write(path: Path, content: bytes = b"x") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def data_dir(tmp_path: Path) -> Path:
    # conftest points ICEDEPOT_DATA_DIR here.
    return tmp_path / "icedepot-data"


def test_help_lists_archive() -> None:
    result = runner.invoke(cli.app, ["--help"])
    assert "archive" in result.output


def test_first_dry_run_creates_no_catalog(tmp_path: Path) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    write(folder / "trip" / "b.jpg", b"0123456789")
    write(folder / "c.jpg", b"abc")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Archive plan for the folder 2019 of the archive:" in result.output
    assert "To upload: 2 files, 13 bytes." in result.output
    assert "Already archived: 0 files." in result.output
    assert "Duplicates inside this folder: 1 file, 10 bytes, not uploaded" in result.output
    assert result.output.rstrip().endswith("Dry run: nothing was uploaded and nothing was changed.")
    assert not data_dir(tmp_path).exists()


def test_dry_run_against_the_catalog(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    write(folder / "IMG_1.jpg", b"new")
    write(folder / "copy.jpg", b"archived")
    write(folder / "same.jpg", b"same")
    with catalog.open_catalog() as cat:
        for key, content in (
            ("data/photos/IMG_1.jpg", b"old"),
            ("data/photos/a.jpg", b"archived"),
            ("data/photos/same.jpg", b"same"),
        ):
            cat.add_object(
                key=key,
                collection="photos",
                rel_path=key.removeprefix("data/photos/"),
                size=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                mtime_ns=1,
                status=catalog.STATUS_VERIFIED,
                bucket=BUCKET,
            )
    before = (data_dir(tmp_path) / "catalog.sqlite").read_bytes()
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "To upload: 1 file, 3 bytes." in result.output
    assert "Already archived: 1 file." in result.output
    assert "Duplicates of archived files: 1 file, 8 bytes" in result.output
    assert "Renamed so nothing archived is overwritten (1):" in result.output
    assert "IMG_1.jpg -> data/photos/IMG_1 (2).jpg" in result.output
    assert (data_dir(tmp_path) / "catalog.sqlite").read_bytes() == before


def test_collection_option(tmp_path: Path) -> None:
    write(tmp_path / "src" / "a.jpg")
    result = runner.invoke(
        cli.app, ["archive", str(tmp_path / "src"), "--dry-run", "--collection", "Trips"]
    )
    assert result.exit_code == 0, result.output
    assert "the folder Trips of the archive" in result.output


def no_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("a file was read")

    monkeypatch.setattr(builtins, "open", fail)
    monkeypatch.setattr(pathlib.Path, "open", fail)
    monkeypatch.setattr(scanner, "scan", fail)


def test_invalid_collection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "a.jpg")
    no_reads(monkeypatch)
    result = runner.invoke(cli.app, ["archive", str(tmp_path), "--dry-run", "--collection", "../b"])
    assert result.exit_code == 1
    assert "'..' cannot be the name of a folder" in result.output


def test_unusable_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "src" / "a.jpg")
    with catalog.open_catalog():
        pass
    with sqlite3.connect(data_dir(tmp_path) / "catalog.sqlite") as db:
        db.execute("PRAGMA user_version = 99")
    db.close()
    monkeypatch.setattr(scanner, "scan", lambda *a, **k: pytest.fail("scanned"))
    result = runner.invoke(cli.app, ["archive", str(tmp_path / "src"), "--dry-run"])
    assert result.exit_code == 1
    assert "newer IceDepot" in result.output


def test_missing_folder(tmp_path: Path) -> None:
    result = runner.invoke(cli.app, ["archive", str(tmp_path / "nope"), "--dry-run"])
    assert result.exit_code == 1
    assert "nope" in result.output


def test_not_enough_space(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write(tmp_path / "movie.mov", b"x" * 2500)
    monkeypatch.setattr(scanner, "is_cloud_only", lambda st: True)
    monkeypatch.setattr(scanner, "free_bytes", lambda _: 5 * 10**8)
    monkeypatch.setattr(scanner, "sha256_of", lambda *_: pytest.fail("a file was read"))
    result = runner.invoke(cli.app, ["archive", str(tmp_path), "--dry-run"])
    assert result.exit_code == 1
    assert "need 1.0 GB free" in result.output
    assert "has 500.0 MB free. Nothing was read." in result.output


def test_key_too_long_is_listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A real 1,025-byte path does not fit in Windows' default path limit, so the limit is
    # lowered here; the limit itself is tested in tests/unit/core/test_plan.py.
    monkeypatch.setattr(plan, "MAX_KEY_BYTES", 20)
    folder = tmp_path / "p"
    write(folder / "short.jpg")
    write(folder / "a-much-longer-name.jpg")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Not archived, key longer than 1,024 bytes: shorten the path (1):" in result.output
    assert "  a-much-longer-name.jpg" in result.output
    assert "To upload: 1 file" in result.output


def test_dry_run_makes_no_aws_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The dry run may read the AWS CLI's saved region (a session reads local settings only), but
    # it must never create a client, resolve credentials or sign in.
    def no_aws(*args: object, **kwargs: object) -> None:
        raise AssertionError("an AWS client was created or credentials were read")

    monkeypatch.setattr(boto3, "client", no_aws)
    monkeypatch.setattr(boto3, "resource", no_aws)
    monkeypatch.setattr(boto3.session.Session, "client", no_aws)
    monkeypatch.setattr(boto3.session.Session, "resource", no_aws)
    monkeypatch.setattr(boto3.session.Session, "get_credentials", no_aws)
    monkeypatch.setattr(botocore.session.Session, "create_client", no_aws)
    monkeypatch.setattr(botocore.session.Session, "get_credentials", no_aws)
    monkeypatch.setattr(auth, "connect", no_aws)
    write(tmp_path / "p" / "a.jpg")
    result = runner.invoke(cli.app, ["archive", str(tmp_path / "p"), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "To upload: 1 file" in result.output


def test_dry_run_prints_the_cost_estimate(tmp_path: Path) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    write(folder / "c.jpg", b"abc")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert (
        "Cost estimate (US East (N. Virginia), us-east-1; prices checked 2026-12-17):"
        in result.output
    )
    assert "Upload, once: under $0.01 (2 upload requests, 2 checks)." in result.output
    assert "Storage: under $0.01 a month." in result.output
    assert (
        "Least storage charge, as Deep Archive bills each file for 180 days: under $0.01."
        in result.output
    )
    assert "Includes 2 thumbnails of photos and videos, kept in S3 Standard." in result.output
    assert result.output.index("Cost estimate") > result.output.index("To upload:")
    assert result.output.rstrip().endswith("Dry run: nothing was uploaded and nothing was changed.")
    assert not data_dir(tmp_path).exists()


def test_dry_run_counts_thumbnails_of_a_photo_and_a_video(tmp_path: Path) -> None:
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    write(folder / "clip.MP4", b"abc")
    write(folder / "notes.txt", b"x")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Includes 3 thumbnails of photos and videos" in result.output


def test_dry_run_with_nothing_to_upload_has_no_estimate(tmp_path: Path) -> None:
    folder = tmp_path / "photos"
    write(folder / "a.jpg", b"archived")
    with catalog.open_catalog() as cat:
        cat.add_object(
            key="data/photos/a.jpg",
            collection="photos",
            rel_path="a.jpg",
            size=8,
            sha256=hashlib.sha256(b"archived").hexdigest(),
            mtime_ns=1,
            status=catalog.STATUS_VERIFIED,
            bucket=BUCKET,
        )
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Cost estimate" not in result.output


def test_estimate_in_the_bucket_region(tmp_path: Path) -> None:
    config.save(config.Settings(region="ap-southeast-2"))
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Cost estimate (Asia Pacific (Sydney), ap-southeast-2;" in result.output


def test_estimate_region_from_the_aws_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No IceDepot setting: the region the AWS CLI saved, as the sign-in uses it.
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-southeast-1")
    monkeypatch.delenv("AWS_REGION", raising=False)
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Cost estimate (Asia Pacific (Singapore), ap-southeast-1;" in result.output


def test_no_estimate_for_a_region_without_prices(tmp_path: Path) -> None:
    config.save(config.Settings(region="af-south-1"))
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Cost estimate not available: IceDepot has no prices for af-south-1." in result.output
    assert "$" not in result.output.split("Cost estimate not available")[1]


def test_unreadable_settings_stop_a_folder_but_not_chosen_files(tmp_path: Path) -> None:
    """What to leave out is not known, so nothing of the folder is read."""
    data_dir(tmp_path).mkdir(parents=True)
    (data_dir(tmp_path) / config.CONFIG_FILE).write_text("region = [", encoding="utf-8")
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 1 and config.CONFIG_FILE in result.output
    result = runner.invoke(cli.app, ["archive", str(folder / "a.jpg"), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Cost estimate (US East (N. Virginia), us-east-1;" in result.output


def test_estimate_with_unreadable_aws_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_PROFILE", "no-such-profile")
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run"])
    assert result.exit_code == 0, result.output
    assert "Cost estimate (US East (N. Virginia), us-east-1;" in result.output


def test_files_left_out_in_the_settings(tmp_path: Path) -> None:
    config.save(config.Settings(leave_out=rules.checked(["*.bak"], larger_than="1KB")))
    folder = tmp_path / "2019"
    write(folder / "a.jpg", b"0123456789")
    write(folder / "a.bak", b"01234")
    write(folder / "film.mov", bytes(1001))
    for extra in ([], ["--chunked"]):
        result = runner.invoke(cli.app, ["archive", str(folder), "--dry-run", *extra])
        assert result.exit_code == 0, result.output
        assert "1 file to archive, 10 bytes" in result.output
        assert "Left out by your rules, 1.0 KB (2):" in result.output
        assert "a.bak: its name matches *.bak" in result.output
        assert "film.mov: larger than 1 KB" in result.output
    chosen = [str(folder / "film.mov"), str(folder / "a.bak")]
    result = runner.invoke(cli.app, ["archive", *chosen, "--dry-run", "--ignore", "*.bak"])
    assert "1 file to archive, 1.0 KB" in result.output


def test_chosen_files_left_out_with_ignore_are_said(tmp_path: Path) -> None:
    write(tmp_path / "2019" / "a.jpg", b"0123456789")
    write(tmp_path / "2019" / "a.bak", b"01234")
    chosen = [str(tmp_path / "2019" / name) for name in ("a.jpg", "a.bak")]
    result = runner.invoke(cli.app, ["archive", *chosen, "--dry-run", "--ignore", "*.bak"])
    assert result.exit_code == 0, result.output
    assert "a.bak: its name matches *.bak" in result.output
    assert "Cannot be read" not in result.output
