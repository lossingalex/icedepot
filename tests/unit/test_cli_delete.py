# SPDX-License-Identifier: Apache-2.0
"""`icedepot delete` (specs/command-line, specs/archive-delete). moto and temporary folders only."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws
from typer.testing import CliRunner

from icedepot.cli import main as cli
from icedepot.core import (
    auth,
    catalog,
    config,
    delete_limit,
    deletions,
    marker,
    media,
    place_delete,
    status,
    storage,
)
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
        raise auth.AdminNeedsMfa(delete_limit.OLD_SETUP)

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


# --- --place (specs/archive-delete, a folder or a file where it is shown) -----------------


def add_file(s3: Any, key: str, *also_at: str) -> None:
    """One more archived file, also found at the places of ``also_at``."""
    collection, _, rel_path = key.removeprefix("data/").partition("/")
    sha = hashlib.sha256(key.encode()).hexdigest()
    with catalog.open_catalog() as cat:
        found = cat.add_object(
            bucket=BUCKET,
            key=key,
            collection=collection,
            rel_path=rel_path,
            size=5,
            sha256=sha,
            mtime_ns=0,
            status=catalog.STATUS_VERIFIED,
        )
        for place in also_at:
            cat.add_alias(found.id, *place.split("/", 1))
    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=b"photo",
        StorageClass="DEEP_ARCHIVE",
        Metadata={storage.META_SHA256: sha},
    )


def shown() -> list[str]:
    with catalog.open_read_only() as cat:
        return [
            "/".join(row)
            for row in cat.query("SELECT place_collection, place_path FROM objects ORDER BY 1, 2")
        ]


def test_place_deletes_a_folder(s3: Any) -> None:
    add_file(s3, "data/trips/Samui/a.jpg")
    add_file(s3, "data/trips/Samui/b.jpg", "phone/b.jpg")
    result = delete("--place", "trips/Samui", answer="delete")
    assert result.exit_code == 0, result.output
    assert (
        f"1 file, 5 bytes, leaves the archive of bucket {BUCKET} for good:\n"
        "  trips/Samui/a.jpg\n" in result.output
    )
    assert "This cannot be undone. Your local files are not touched." in result.output
    assert (
        "1 file is in another folder too, and stays in the archive there:\n"
        "  trips/Samui/b.jpg -> stays at phone/b.jpg\n" in result.output
    )
    assert "Deleted 1 file and 0 thumbnails" in result.output
    assert "Taken out of the folder, still archived: 1 file." in result.output
    assert "Catalog snapshot saved: _catalog/" in result.output
    assert shown() == ["phone/b.jpg", "trips/IMG_1.jpg"]
    assert not present(s3, "data/trips/Samui/a.jpg") and present(s3, "data/trips/Samui/b.jpg")


def test_photos_of_the_photos_import_are_still_in_the_album(s3: Any) -> None:
    line = (
        "1 file came from Apple Photos. If this photo is still in Photos, take it out of the album"
    )
    add_file(s3, "data/apple-photos/2019/a.jpg")
    add_file(s3, "data/apple-photos/2020/b.jpg")
    result = delete("--place", "apple-photos/2019", answer="delete")
    assert result.exit_code == 0 and result.output.count(line) == 2  # before and after
    result = delete("data/apple-photos/2020/b.jpg", answer="no")
    assert result.exit_code == 1 and result.output.count(line) == 1
    result = delete("data/apple-photos/2020/b.jpg", answer="delete")
    assert result.exit_code == 0 and result.output.count(line) == 2
    assert "Apple Photos" not in delete(KEY, answer="delete").output


def test_place_deletes_one_file(s3: Any) -> None:
    add_file(s3, "data/trips/IMG_2.jpg")
    result = delete("--place", "trips/IMG_1.jpg", answer="delete")
    assert result.exit_code == 0, result.output
    assert "Taken out" not in result.output
    assert shown() == ["trips/IMG_2.jpg"]


def test_place_needs_no_word_and_no_role_when_every_file_stays(
    s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(_connection: auth.Connection) -> Any:
        raise auth.AdminNeedsMfa(delete_limit.OLD_SETUP)

    monkeypatch.setattr(auth, "admin_client", refused)
    add_file(s3, "data/trips/Samui/b.jpg", "phone/b.jpg")
    result = delete("--place", "trips/Samui", answer="n")
    assert result.exit_code == 1
    assert "Nothing was deleted." in result.output
    assert "trips/Samui/b.jpg" in shown()
    result = delete("--place", "trips/Samui", answer="y")
    assert result.exit_code == 0, result.output
    assert "Type delete" not in result.output
    assert "Deletion record" not in result.output
    assert shown() == ["phone/b.jpg", "trips/IMG_1.jpg"]
    result = delete("--place", "trips", answer="delete")
    assert result.exit_code == 1
    assert "MFA in the last 12 hours" in result.output
    assert present(s3, KEY)


def test_place_that_leads_nowhere_and_wrong_use(s3: Any) -> None:
    result = delete("--place", "trips/nope", answer="delete")
    assert result.exit_code == 1
    assert "No archived file is there. Nothing was deleted." in result.output
    result = delete("--place", "/", answer="delete")
    assert result.exit_code == 1
    assert "Choose a folder. Nothing was deleted." in result.output
    assert delete().exit_code == 2
    assert delete(KEY, "--place", "trips").exit_code == 2
    assert present(s3, KEY)


def test_place_word_not_typed_and_lock_busy(s3: Any) -> None:
    result = delete("--place", "trips", answer="y")
    assert result.exit_code == 1
    assert "Nothing was deleted." in result.output
    held = marker.acquire(s3, BUCKET, device="laptop")
    result = delete("--place", "trips", answer="delete")
    assert result.exit_code == 1
    assert "Nothing was deleted." in result.output
    held.release()
    assert present(s3, KEY)


def test_place_that_changed_while_asking(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    real = place_delete.run

    def changed(*args: Any, **kwargs: Any) -> place_delete.Outcome:
        with catalog.open_catalog() as cat:
            found = cat.object_by_key(KEY, BUCKET)
            assert found is not None
            cat.add_alias(found.id, "phone", "IMG_1.jpg")
        return real(*args, **kwargs)

    monkeypatch.setattr(place_delete, "run", changed)
    result = delete("--place", "trips", answer="delete")
    assert result.exit_code == 1
    assert "The archive changed since the plan was made. Nothing was deleted." in result.output
    assert present(s3, KEY)


def test_place_with_a_file_moved_there_and_many_files(s3: Any) -> None:
    with catalog.open_catalog() as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None
        for number in range(25):
            cat.add_alias(found.id, "junk", f"{number:02}.jpg")
    add_file(s3, "data/family/party.jpg")
    assert runner.invoke(cli.app, ["move", "family", "--to", "junk", "--yes"]).exit_code == 0
    result = delete("--place", "junk", answer="")
    assert (
        "  junk/family/party.jpg (moved here; the bucket holds it as data/family/party.jpg)"
        in result.output
    )
    assert "  junk/19.jpg -> stays at trips/IMG_1.jpg\n  and 5 more\n" in result.output


def test_place_partly_deleted_is_said(s3: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    class Refuses:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **_kwargs: Any) -> Any:
            return {"Errors": [{"Code": "InternalError", "Key": KEY}]}

    monkeypatch.setattr(auth, "admin_client", lambda _connection: Refuses())
    result = delete("--place", "trips", answer="delete")
    assert result.exit_code == 1
    assert f"Error: stopped at {KEY}" in result.output
    assert "Run the same command again to go on with the rest." in result.output
    assert present(s3, KEY)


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
