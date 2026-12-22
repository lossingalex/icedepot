# SPDX-License-Identifier: Apache-2.0
"""`icedepot delete` (specs/command-line, specs/archive-delete). moto and temporary folders only."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import auth, catalog, config, deletions, marker, media, status, storage
from icedepot.core import remove_path as core_remove_path
from tests import fakes

runner = CliRunner()
REGION = "eu-west-3"
BUCKET = f"icedepot-123456789012-{REGION}"
SHA = "cd" * 32
KEY = "data/trips/IMG_1.jpg"
THUMB = storage.thumbnail_key(SHA, media.P512)


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    with mock_aws():
        connection = auth.connect(settings=config.Settings(region=REGION))
        overview = status.Overview(connection, fakes.all_ok())
        monkeypatch.setattr(status, "overview", lambda: overview)
        client = boto3.client("s3", region_name=REGION)
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": REGION}
        )
        client.put_bucket_versioning(Bucket=BUCKET, VersioningConfiguration={"Status": "Enabled"})
        # moto does not evaluate IAM: the everyday client stands for IceDepotAdmin.
        monkeypatch.setattr(auth, "admin_client", lambda _connection: client)
        with catalog.open_catalog() as cat:
            found = cat.add_object(
                bucket=BUCKET,
                key=KEY,
                collection="trips",
                rel_path="IMG_1.jpg",
                size=5,
                sha256=SHA,
                mtime_ns=0,
                status=catalog.STATUS_VERIFIED,
            )
            cat.set_media(found.id, media.Media(kind=media.PHOTO))
            cat.add_thumb(found.id, media.P512, THUMB, 4)
        client.put_object(
            Bucket=BUCKET,
            Key=KEY,
            Body=b"photo",
            StorageClass="DEEP_ARCHIVE",
            Metadata={storage.META_SHA256: SHA},
        )
        client.put_object(Bucket=BUCKET, Key=THUMB, Body=b"webp")
        yield client


def delete(*args: str, answer: str = "") -> Any:
    return runner.invoke(cli.app, ["delete", *args], input=f"{answer}\n")


def present(s3: Any, key: str) -> bool:
    answer = s3.list_object_versions(Bucket=BUCKET, Prefix=key)
    return bool(answer.get("Versions") or answer.get("DeleteMarkers"))


def test_delete_after_typing_the_word(s3: Any) -> None:
    result = delete(KEY, answer="delete")
    assert result.exit_code == 0, result.output
    assert f"Bucket {BUCKET}: 1 file to delete, 5 bytes." in result.output
    assert "trips/IMG_1.jpg (data/trips/IMG_1.jpg): upload date not recorded" in result.output
    assert "cannot estimate the charge" in result.output
    assert "This cannot be undone. Your local files are not touched." in result.output
    assert "Type delete to delete these files for good" in result.output
    assert f"Deleted: {KEY}" in result.output
    assert "Deleted 1 file and 1 thumbnail or preview." in result.output
    assert "Catalog snapshot saved: _catalog/" in result.output
    assert not present(s3, KEY)
    assert not present(s3, THUMB)
    assert present(s3, deletions.PREFIX)
    with catalog.open_read_only() as cat:
        assert cat.object_by_key(KEY, BUCKET) is None


@pytest.mark.parametrize("answer", ["", "yes", "y", "DELETE now"])
def test_any_other_answer_deletes_nothing(s3: Any, answer: str) -> None:
    result = delete(KEY, answer=answer)
    assert result.exit_code == 1
    assert "Nothing was deleted." in result.output
    assert present(s3, KEY) and present(s3, THUMB)
    assert not present(s3, deletions.PREFIX)
    with catalog.open_read_only() as cat:
        assert cat.object_by_key(KEY, BUCKET) is not None


def test_there_is_no_yes_option(s3: Any) -> None:
    result = runner.invoke(cli.app, ["delete", KEY, "--yes"])
    assert result.exit_code == 2
    assert present(s3, KEY)


def test_unknown_key(s3: Any) -> None:
    result = delete("data/trips/nope.jpg", answer="delete")
    assert result.exit_code == 1
    assert "not an archived file" in result.output
    assert "Nothing was deleted." in result.output


def test_admin_role_refused_before_the_question(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(_connection: auth.Connection) -> Any:
        raise auth.AdminUnavailable(auth.ADMIN_NEEDS_MFA)

    monkeypatch.setattr(auth, "admin_client", refused)
    result = delete(KEY, answer="delete")
    assert result.exit_code == 1
    assert "MFA in the last 12 hours" in result.output
    assert "Type delete" not in result.output
    assert present(s3, KEY)


def test_lock_busy(s3: Any) -> None:
    held = marker.acquire(s3, BUCKET, device="laptop")
    result = delete(KEY, answer="delete")
    assert result.exit_code == 1
    assert "Nothing was deleted." in result.output
    assert present(s3, KEY)
    held.release()


def test_not_signed_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(status, "overview", fakes.overview())
    result = delete(KEY, answer="delete")
    assert result.exit_code == 1
    assert "Nothing was changed." in result.output


def test_help_mentions_mfa_and_local_files() -> None:
    result = runner.invoke(cli.app, ["delete", "--help"])
    assert result.exit_code == 0
    assert "MFA" in result.output and "local files are not touched" in result.output


def test_leftover_thumbnail_and_partly_deleted_are_said(
    s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    class RefusingThumbs:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> Any:
            if kwargs["Delete"]["Objects"][0]["Key"] == THUMB:
                return {"Errors": [{"Code": "AccessDenied", "Key": THUMB}]}
            return s3.delete_objects(**kwargs)

    monkeypatch.setattr(auth, "admin_client", lambda _connection: RefusingThumbs())
    result = delete(KEY, answer="delete")
    assert result.exit_code == 0, result.output
    assert f"Deleted: {KEY}" in result.output
    assert "Left in the bucket" in result.output and THUMB in result.output
    assert present(s3, THUMB) and not present(s3, KEY)


def test_partly_deleted_is_said(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    class DeletesThenRefuses:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> Any:
            s3.delete_objects(**kwargs)
            return {"Errors": [{"Code": "InternalError", "Key": KEY}]}

    monkeypatch.setattr(auth, "admin_client", lambda _connection: DeletesThenRefuses())
    result = delete(KEY, answer="delete")
    assert result.exit_code == 1
    assert "may be partly deleted, and stays recorded as missing" in result.output
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None and found.status == catalog.STATUS_MISSING


# --- remove-path (specs/remove-path) --------------------------------------------------


def remove_path(*args: str, answer: str = "") -> Any:
    return runner.invoke(cli.app, ["remove-path", *args], input=f"{answer}\n")


def add_alias(rel_path: str = "IMG_1.jpg") -> None:
    with catalog.open_catalog() as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None
        cat.add_alias(found.id, "phone", rel_path)


def aliases() -> list[str]:
    with catalog.open_read_only() as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None
        return cat.alias_paths(found.id)


def test_warnings_after_removing_a_path_are_printable(
    s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_alias()
    real = core_remove_path.run

    def warned(*args: Any, **kwargs: Any) -> core_remove_path.Outcome:
        outcome = real(*args, **kwargs)
        outcome.warnings.append("odd name \x1b[2J in the bucket")
        return outcome

    monkeypatch.setattr(core_remove_path, "run", warned)
    result = remove_path(KEY, "phone/IMG_1.jpg", answer="y")
    assert result.exit_code == 0, result.output
    assert "Warning: odd name \\x1b[2J in the bucket" in result.output


def test_remove_one_path(s3: Any) -> None:
    add_alias()
    refused = remove_path(KEY, "phone/IMG_1.jpg", answer="n")
    assert refused.exit_code == 1
    assert "Nothing was changed." in refused.output
    assert aliases() == ["phone/IMG_1.jpg"]
    result = remove_path(KEY, "phone/IMG_1.jpg", answer="y")
    assert result.exit_code == 0, result.output
    assert f"The archived file {KEY} stays, with its path trips/IMG_1.jpg." in result.output
    assert "Removed the path phone/IMG_1.jpg. Record: _deletions/" in result.output
    assert aliases() == []
    assert present(s3, KEY)


def test_remove_path_refusals(s3: Any) -> None:
    result = remove_path(KEY, "trips/IMG_1.jpg", "--yes")
    assert result.exit_code == 1
    assert "stored under" in result.output
    add_alias()
    marker.acquire(s3, BUCKET, device="laptop")
    result = remove_path(KEY, "phone/IMG_1.jpg", "--yes")
    assert result.exit_code == 1
    assert "Nothing was changed." in result.output
    assert aliases() == ["phone/IMG_1.jpg"]
