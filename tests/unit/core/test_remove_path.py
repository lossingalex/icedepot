# SPDX-License-Identifier: Apache-2.0
"""Remove one path of an archived file: specs/remove-path. moto and temporary folders only."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import (
    archive,
    catalog,
    deletions,
    marker,
    plan,
    rebuild,
    remove_path,
    report,
    scanner,
    storage,
    sync,
)
from tests.s3_checksums import BUCKET, REGION, emulate_checksums, make_bucket

KEY = "data/photos/a.jpg"


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        emulate_checksums(client)
        yield client


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """a.jpg, found again as copy/a.jpg and old/a.jpg."""
    root = tmp_path / "photos"
    for name in ("a.jpg", "copy/a.jpg", "old/a.jpg"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"one photo")
    return root


def archive_folder(
    folder: Path, s3: Any, app: Path | None = None, batch_id: str | None = None
) -> None:
    with catalog.open_catalog(app) as cat:
        hashes = scanner.hash_files(scanner.scan(folder))
        made = plan.build_plan(hashes, "photos", cat, bucket=BUCKET)
        result = archive.carry_out(
            made,
            s3,
            BUCKET,
            cat,
            source=folder,
            part_size=storage.MIN_PART_SIZE,
            batch_id=batch_id,
        )
        assert result.ok


def paths(app: Path | None = None) -> list[str]:
    with catalog.open_read_only(app) as cat:
        found = cat.object_by_key(KEY, BUCKET)
        assert found is not None
        assert found.status == catalog.STATUS_VERIFIED
        return cat.alias_paths(found.id)


def remove(s3: Any, path: str = "photos/copy/a.jpg", **options: Any) -> remove_path.Outcome:
    with catalog.open_read_only() as cat:
        removal = remove_path.plan(cat, BUCKET, KEY, path)
    return remove_path.run(removal, s3=s3, **options)


def test_one_path_goes_and_the_file_stays(folder: Path, s3: Any) -> None:
    archive_folder(folder, s3)
    outcome = remove(s3)
    assert paths() == ["photos/old/a.jpg"]
    assert outcome.saved is not None
    assert outcome.warnings == []
    assert storage.head(s3, BUCKET, KEY) is not None
    body = json.loads(s3.get_object(Bucket=BUCKET, Key=outcome.record_key)["Body"].read())
    assert body["objects"] == []
    assert body["paths"] == [{"key": KEY, "collection": "photos", "rel_path": "copy/a.jpg"}]
    # The local copy at that path is no longer called safe to delete, and is still there.
    with catalog.open_read_only() as cat:
        found = report.build(scanner.scan(folder), "photos", cat, BUCKET)
    assert [item.rel_path for item in found.not_safe] == ["copy/a.jpg"]
    assert (folder / "copy" / "a.jpg").exists()


def test_plan_refusals(folder: Path, s3: Any) -> None:
    archive_folder(folder, s3)
    with catalog.open_read_only() as cat:
        for key, path, words in (
            ("data/photos/x.jpg", "photos/copy/a.jpg", "not an archived file"),
            (KEY, "photos/a.jpg", "stored under"),
            (KEY, "photos/other/a.jpg", "not a recorded path"),
        ):
            with pytest.raises(remove_path.RemovePathError, match=words):
                remove_path.plan(cat, BUCKET, key, path)
        found = remove_path.plan(cat, BUCKET, KEY, "photos/old/a.jpg")
    assert found.stored_path == "photos/a.jpg"
    assert found.other_paths == ("photos/copy/a.jpg",)


@pytest.mark.parametrize("known", [True, False])
def test_a_delete_cut_off_on_another_computer_is_taken_in(
    folder: Path, s3: Any, monkeypatch: pytest.MonkeyPatch, known: bool
) -> None:
    """Its record came before the one of this path, so the count of records alone hides it."""
    (folder / "b.jpg").write_bytes(b"another photo")
    archive_folder(folder, s3)
    remove(s3)
    other = "data/photos/b.jpg"
    deletions.write(s3, BUCKET, datetime.now(UTC), "laptop", objects=[{"key": other}])
    s3.delete_object(Bucket=BUCKET, Key=other)
    if not known:  # S3 does not say it at first: then the save looks again

        def fails(*_: object) -> bool:
            raise sync.SyncError("no answer")

        monkeypatch.setattr(sync, "missed_delete", fails)
    outcome = remove(s3, "photos/old/a.jpg")
    assert outcome.merged is not None and outcome.warnings == []
    assert paths() == []
    with catalog.open_read_only() as cat:
        assert cat.object_by_key(other, BUCKET) is None
    assert sync.look(s3, BUCKET)


def test_rebuild_leaves_the_path_out(folder: Path, s3: Any) -> None:
    archive_folder(folder, s3)
    remove(s3)
    result = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    assert result.paths_removed == 1
    assert result.clean
    found = result.catalog.object_by_key(KEY, BUCKET)
    assert found is not None
    assert result.catalog.alias_paths(found.id) == ["photos/old/a.jpg"]


def test_archiving_the_path_again_brings_it_back(
    folder: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clock of the computer that archives is an hour behind: the times of S3 decide."""
    archive_folder(folder, s3)
    remove(s3)
    later = datetime.now(UTC) + timedelta(minutes=1)
    monkeypatch.setattr("moto.s3.models.utcnow", lambda: later.replace(tzinfo=None))
    archive_folder(folder, s3, batch_id=archive.new_batch_id(later - timedelta(hours=1)))
    assert sorted(paths()) == ["photos/copy/a.jpg", "photos/old/a.jpg"]
    result = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    assert result.paths_removed == 0
    found = result.catalog.object_by_key(KEY, BUCKET)
    assert found is not None
    assert "photos/copy/a.jpg" in result.catalog.alias_paths(found.id)


def test_another_computer_with_its_own_changes(folder: Path, s3: Any, tmp_path: Path) -> None:
    other = tmp_path / "other-app"
    archive_folder(folder, s3)
    sync.sync(s3, BUCKET)
    sync.sync(s3, BUCKET, folder=other)
    remove(s3)
    (folder / "new.jpg").write_bytes(b"another photo")
    archive_folder(folder, s3, other)
    assert "photos/copy/a.jpg" in paths(other)
    result = sync.sync(s3, BUCKET, folder=other)
    assert result.action is sync.Action.MERGED
    assert paths(other) == ["photos/old/a.jpg"]


def test_record_refused_changes_nothing(
    folder: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_folder(folder, s3)
    put = s3.put_object

    def refuse(**kwargs: Any) -> Any:
        if str(kwargs["Key"]).startswith(deletions.PREFIX):
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")
        return put(**kwargs)

    monkeypatch.setattr(s3, "put_object", refuse)
    with pytest.raises(remove_path.RemovePathError, match="nothing was changed"):
        remove(s3)
    assert len(paths()) == 2
    marker.check(s3, BUCKET)  # the lock was given back


def test_snapshot_problem_is_a_warning(
    folder: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive_folder(folder, s3)

    def fail(*_: object, **__: object) -> None:
        raise sync.SyncError("no")

    monkeypatch.setattr(sync, "save_under_lock", fail)
    outcome = remove(s3)
    assert "Catalog snapshot not saved" in outcome.warnings[0]
    assert paths() == ["photos/old/a.jpg"]


@pytest.mark.parametrize(
    "extra",
    [
        {"deleted_at": "not a date", "paths": [{"key": KEY}]},
        {"deleted_at": "2026-12-22T10:00:00", "paths": "x"},
        {"deleted_at": "2026-12-22T10:00:00", "paths": ["x", {"key": KEY, "collection": 1}]},
    ],
)
def test_odd_records_remove_nothing(s3: Any, extra: dict[str, Any]) -> None:
    body = json.dumps({"kind": deletions.KIND, "objects": [], **extra}).encode()
    s3.put_object(Bucket=BUCKET, Key="_deletions/x.json", Body=body)
    assert deletions.read(s3, BUCKET) == deletions.Records()
