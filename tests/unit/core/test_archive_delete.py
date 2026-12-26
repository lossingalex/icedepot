# SPDX-License-Identifier: Apache-2.0
"""Delete from the archive: specs/archive-delete. moto and temporary folders only, no real AWS."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from icedepot.core import (
    archive,
    archive_delete,
    auth,
    catalog,
    config,
    cost,
    delete_limit,
    deletions,
    marker,
    media,
    plan,
    rebuild,
    report,
    scanner,
    search,
    snapshot,
    storage,
    sync,
)
from icedepot.core.catalog import STATUS_MISSING, STATUS_UPLOADING, STATUS_VERIFIED
from tests.browse_fixtures import swapped_ids
from tests.media_fixtures import photo
from tests.s3_checksums import BUCKET, REGION, emulate_checksums, make_bucket

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        emulate_checksums(client)
        yield client


@pytest.fixture
def cat(tmp_path: Path) -> Iterator[catalog.Catalog]:
    with catalog.open_catalog(tmp_path / "app") as opened:
        yield opened


def archive_folder(folder: Path, s3: Any, cat: catalog.Catalog) -> None:
    hashes = scanner.hash_files(scanner.scan(folder))
    archive_plan = plan.build_plan(hashes, "photos", cat, bucket=BUCKET)
    result = archive.carry_out(
        archive_plan, s3, BUCKET, cat, source=folder, part_size=storage.MIN_PART_SIZE
    )
    assert result.ok


def archived(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> dict[str, catalog.ArchivedObject]:
    """Three photos archived: a.jpg, b.jpg and copy/a.jpg (an alias of a.jpg)."""
    folder = tmp_path / "photos"
    photo(folder / "a.jpg", (320, 200))
    photo(folder / "b.jpg", (200, 320))
    (folder / "copy").mkdir()
    (folder / "copy" / "a.jpg").write_bytes((folder / "a.jpg").read_bytes())
    archive_folder(folder, s3, cat)
    found = {}
    for name in ("a.jpg", "b.jpg"):
        obj = cat.object_by_key(f"data/photos/{name}", BUCKET)
        assert obj is not None
        found[name] = obj
    return found


def keys(s3: Any, prefix: str = "") -> list[str]:
    answer = s3.list_object_versions(Bucket=BUCKET, Prefix=prefix)
    found = [v["Key"] for v in answer.get("Versions", []) + answer.get("DeleteMarkers", [])]
    return sorted(found)


def admin(s3: Any) -> Any:
    return s3  # moto does not evaluate IAM: the same client stands for IceDepotAdmin


# Plan


def test_plan_lists_the_file_its_other_paths_and_thumbnails(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    thumbs = [t.key for t in cat.thumbs_for(found["a.jpg"].id)]
    assert thumbs
    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"], now=NOW)
    [item] = deletion.items
    assert item.key == "data/photos/a.jpg"
    assert item.path == "photos/a.jpg"
    assert item.aliases == ("photos/copy/a.jpg",)
    assert sorted(item.thumbs) == sorted(thumbs)
    assert item.in_bucket
    lines = archive_delete.summary_lines(deletion)
    assert lines[0].startswith("photos/a.jpg (data/photos/a.jpg): stored ")
    assert "  also recorded at photos/copy/a.jpg" in lines
    assert any("thumbnail" in line for line in lines)
    # Planning writes nothing.
    assert "data/photos/a.jpg" in keys(s3, "data/")
    assert keys(s3, archive_delete.DELETIONS_PREFIX) == []


def test_early_deletion_charge(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> None:
    found = archived(tmp_path, s3, cat)
    uploaded = archive_delete._parse_time(cat.upload_time(found["a.jpg"].id))
    assert uploaded is not None
    prices = cost.prices_for(REGION)
    assert prices is not None
    soon = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"], now=uploaded + timedelta(30))
    [item] = soon.items
    assert item.days_stored == 30
    assert item.remaining_days == 150
    expected = archive_delete.early_charge(found["a.jpg"].size, 150, prices)
    assert item.charge == expected
    assert soon.charge == expected > 0
    assert soon.charge_text().startswith("Early-deletion charge: under $0.01.")
    assert "at least 180 days" in soon.charge_text()
    late = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"], now=uploaded + timedelta(200))
    assert late.items[0].remaining_days == 0
    assert late.charge == Decimal(0)
    assert late.charge_text().startswith("No early-deletion charge")


def test_charge_formula() -> None:
    prices = cost.prices_for("us-east-1")
    assert prices is not None
    size = 10**9 - 40 * 1024  # one GB billed with the overhead
    assert archive_delete.early_charge(size, 30, prices) == prices.deep_archive_storage_gb_month
    assert archive_delete.early_charge(size, 0, prices) == 0


def test_without_an_upload_time_the_whole_minimum_counts(cat: catalog.Catalog) -> None:
    obj = cat.add_object(
        bucket=BUCKET,
        key="data/p/x.bin",
        collection="p",
        rel_path="x.bin",
        size=1000,
        sha256="ab" * 32,
        mtime_ns=0,
        status=STATUS_VERIFIED,
    )
    assert cat.upload_time(obj.id) is None
    [item] = archive_delete.plan(cat, BUCKET, [obj.key], now=NOW).items
    assert item.days_stored is None
    assert item.remaining_days == 180
    assert (
        "upload date not recorded"
        in archive_delete.summary_lines(archive_delete.plan(cat, BUCKET, [obj.key], now=NOW))[0]
    )


@pytest.mark.parametrize("when", ["0001-01-01T00:00:00+07:00", "9999-12-31T23:00:00-07:00"])
def test_an_impossible_time_counts_as_not_recorded(when: str) -> None:
    assert archive_delete._parse_time(when) is None
    assert deletions._moment(when) is None


def test_region_without_prices(cat: catalog.Catalog) -> None:
    bucket = "icedepot-123456789012-eu-west-3"
    cat.add_object(
        bucket=bucket,
        key="data/p/x.bin",
        collection="p",
        rel_path="x.bin",
        size=1000,
        sha256="ab" * 32,
        mtime_ns=0,
        status=STATUS_VERIFIED,
    )
    deletion = archive_delete.plan(cat, bucket, ["data/p/x.bin"], now=NOW)
    assert not deletion.priced
    assert deletion.charge is None
    assert "cannot estimate the charge" in deletion.charge_text()


def test_plan_refuses_unknown_other_bucket_and_uploading(cat: catalog.Catalog) -> None:
    cat.add_object(
        bucket=BUCKET,
        key="data/p/up.bin",
        collection="p",
        rel_path="up.bin",
        size=1,
        sha256="cd" * 32,
        mtime_ns=0,
        status=STATUS_UPLOADING,
    )
    cat.add_object(
        bucket="icedepot-123456789012-eu-west-1",
        key="data/p/other.bin",
        collection="p",
        rel_path="other.bin",
        size=1,
        sha256="ef" * 32,
        mtime_ns=0,
        status=STATUS_VERIFIED,
    )
    with pytest.raises(archive_delete.NotFound, match="not an archived file"):
        archive_delete.plan(cat, BUCKET, ["data/p/none.bin"])
    with pytest.raises(archive_delete.NotFound, match="not an archived file"):
        archive_delete.plan(cat, BUCKET, ["data/p/other.bin"])
    with pytest.raises(archive_delete.NotFound, match="still being uploaded"):
        archive_delete.plan(cat, BUCKET, ["data/p/up.bin"])
    with pytest.raises(archive_delete.NotFound, match="No file"):
        archive_delete.plan(cat, BUCKET, [])


def test_missing_file_only_loses_its_records(cat: catalog.Catalog) -> None:
    obj = cat.add_object(
        bucket=BUCKET,
        key="data/p/gone.bin",
        collection="p",
        rel_path="gone.bin",
        size=5000,
        sha256="ab" * 32,
        mtime_ns=0,
        status=STATUS_MISSING,
    )
    [item] = archive_delete.plan(cat, BUCKET, [obj.key], now=NOW).items
    assert not item.in_bucket
    assert item.remaining_days == 0
    assert item.charge == 0


# Confirmation


def test_nothing_happens_without_confirmation(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    archived(tmp_path, s3, cat)
    before = keys(s3)
    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"])
    with pytest.raises(archive_delete.NotConfirmed):
        archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=False)
    with pytest.raises(archive_delete.NotConfirmed):
        archive_delete.run(deletion, s3=s3, admin_s3=admin(s3), confirmed=False)
    assert keys(s3) == before
    assert cat.object_by_key("data/photos/a.jpg", BUCKET) is not None
    assert marker.load(s3, BUCKET).etag is None or marker.load(s3, BUCKET).marker.lock is None


# Deleting


def test_delete_removes_every_version_thumbnails_and_records(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    a = found["a.jpg"]
    thumbs = [t.key for t in cat.thumbs_for(a.id)]
    # A delete marker and a second version of the same content, as a console user could
    # leave them.
    body = (tmp_path / "photos" / "a.jpg").read_bytes()
    s3.delete_object(Bucket=BUCKET, Key=a.key)
    s3.put_object(
        Bucket=BUCKET,
        Key=a.key,
        Body=body,
        Metadata={storage.META_SHA256: a.sha256},
        IfNoneMatch="*",
    )
    other_keys = keys(s3, "data/photos/b.jpg")
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    result = archive_delete.delete(
        deletion,
        s3=s3,
        admin_s3=admin(s3),
        cat=cat,
        confirmed=True,
        device="desk",
        clock=lambda: NOW,
    )
    assert result.deleted == [a.key]
    assert result.failed is None
    assert result.thumbs_removed == len(thumbs)
    assert keys(s3, a.key) == []
    for thumb in thumbs:
        assert keys(s3, thumb) == []
    assert keys(s3, "data/photos/b.jpg") == other_keys
    assert cat.object_by_key(a.key, BUCKET) is None
    assert cat.thumbs_for(a.id) == []
    assert cat.media_for(a.id) is None
    assert cat.alias_paths(a.id) == []
    assert cat.object_by_key("data/photos/b.jpg", BUCKET) is not None
    hits = search.search(cat, BUCKET, search.make_query(words="a.jpg"))
    assert all(hit["key"] != a.key for hit in hits.as_dict()["items"])
    # The record came first and names the file.
    assert result.records[0].startswith("_deletions/20261218T090000Z-")
    body = json.loads(s3.get_object(Bucket=BUCKET, Key=result.records[0])["Body"].read())
    assert body["kind"] == deletions.KIND
    assert body["device"] == "desk"
    assert body["objects"] == [{"key": a.key, "sha256": a.sha256, "size": a.size}]


def test_shared_content_keeps_its_thumbnails(cat: catalog.Catalog, s3: Any) -> None:
    sha = "ab" * 32
    ids = []
    for name in ("one.jpg", "two.jpg"):
        obj = cat.add_object(
            bucket=BUCKET,
            key=f"data/p/{name}",
            collection="p",
            rel_path=name,
            size=4,
            sha256=sha,
            mtime_ns=0,
            status=STATUS_VERIFIED,
        )
        cat.add_thumb(obj.id, "s256", storage.thumbnail_key(sha, "s256"), 3)
        s3.put_object(
            Bucket=BUCKET,
            Key=obj.key,
            Body=b"same",
            Metadata={storage.META_SHA256: sha},
            IfNoneMatch="*",
        )
        ids.append(obj.id)
    s3.put_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha, "s256"), Body=b"web")
    deletion = archive_delete.plan(cat, BUCKET, ["data/p/one.jpg"])
    assert deletion.items[0].thumbs == ()
    assert deletion.items[0].thumbs_kept
    assert "its thumbnails stay" in archive_delete.summary_lines(deletion)[-1]
    archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3, storage.thumbnail_key(sha, "s256")) != []
    # Both at once: the thumbnail goes, once.
    deletion = archive_delete.plan(cat, BUCKET, ["data/p/two.jpg"])
    assert deletion.items[0].thumbs == (storage.thumbnail_key(sha, "s256"),)
    archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3) == sorted(keys(s3, "_deletions/"))


def test_two_files_with_one_content_remove_the_thumbnail_once(
    cat: catalog.Catalog, s3: Any
) -> None:
    sha = "cd" * 32
    for name in ("one.jpg", "two.jpg"):
        obj = cat.add_object(
            bucket=BUCKET,
            key=f"data/p/{name}",
            collection="p",
            rel_path=name,
            size=4,
            sha256=sha,
            mtime_ns=0,
            status=STATUS_VERIFIED,
        )
        cat.add_thumb(obj.id, "s256", storage.thumbnail_key(sha, "s256"), 3)
    deletion = archive_delete.plan(cat, BUCKET, ["data/p/one.jpg", "data/p/two.jpg"])
    assert [len(item.thumbs) for item in deletion.items] == [1, 0]
    assert deletion.thumb_count == 1


def test_record_not_written_means_nothing_deleted(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    archived(tmp_path, s3, cat)
    before = keys(s3)

    class Refusing:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def put_object(self, **_: Any) -> None:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "PutObject")

    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"])
    with pytest.raises(archive_delete.DeleteError, match=r"Nothing was deleted.*AccessDenied"):
        archive_delete.delete(deletion, s3=Refusing(), admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3) == before
    assert cat.object_by_key("data/photos/a.jpg", BUCKET) is not None


def test_a_refused_delete_stops_the_run(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> None:
    archived(tmp_path, s3, cat)

    class RefusingDeletes:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **_: Any) -> dict[str, Any]:
            return {"Errors": [{"Code": "AccessDenied", "Key": "x"}]}

    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg", "data/photos/b.jpg"])
    result = archive_delete.delete(
        deletion, s3=s3, admin_s3=RefusingDeletes(), cat=cat, confirmed=True
    )
    assert result.deleted == []
    assert result.failed is not None and "AccessDenied" in result.failed
    assert result.failed.startswith("data/photos/a.jpg")
    assert result.not_done == ["data/photos/b.jpg"]
    assert result.failed.endswith("it is still archived")
    assert result.partly == []
    for name in ("a.jpg", "b.jpg"):
        found = cat.object_by_key(f"data/photos/{name}", BUCKET)
        assert found is not None and found.status == STATUS_VERIFIED
    assert keys(s3, "data/photos/a.jpg") != []


def test_a_version_left_behind_is_a_failure(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/p/x", Body=b"x", IfNoneMatch="*")

    class Ignoring:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **_: Any) -> dict[str, Any]:
            return {}

    with pytest.raises(archive_delete.DeleteError, match="still holds"):
        archive_delete.remove_every_version(Ignoring(), BUCKET, "data/p/x")


def test_exact_key_only(s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/p/x.jpg", Body=b"x", IfNoneMatch="*")
    s3.put_object(Bucket=BUCKET, Key="data/p/x.jpg.json", Body=b"y", IfNoneMatch="*")
    assert archive_delete.remove_every_version(s3, BUCKET, "data/p/x.jpg") == 1
    assert keys(s3) == ["data/p/x.jpg.json"]


# The whole run


def test_run_takes_the_lock_and_saves_a_snapshot(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    with catalog.open_catalog() as cat:
        archived(tmp_path, s3, cat)
        deletion = archive_delete.plan(cat, BUCKET, ["data/photos/b.jpg"])
    seen: list[Any] = []
    real = archive_delete.delete

    def watching(*args: Any, **kwargs: Any) -> Any:
        seen.append(marker.load(s3, BUCKET).marker.lock)
        return real(*args, **kwargs)

    monkeypatch.setattr(archive_delete, "delete", watching)
    outcome = archive_delete.run(deletion, s3=s3, admin_s3=admin(s3), confirmed=True)
    assert seen[0] is not None  # the lock was held while deleting
    assert outcome.result.deleted == ["data/photos/b.jpg"]
    assert outcome.saved is not None
    assert outcome.warnings == []
    found = marker.load(s3, BUCKET).marker
    assert found.lock is None
    assert found.catalog is not None and found.catalog.snapshot == outcome.saved.key
    with catalog.open_read_only() as cat:
        assert cat.object_by_key("data/photos/b.jpg", BUCKET) is None


def test_run_with_the_lock_busy_deletes_nothing(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    with catalog.open_catalog() as cat:
        archived(tmp_path, s3, cat)
        deletion = archive_delete.plan(cat, BUCKET, ["data/photos/b.jpg"])
    held = marker.acquire(s3, BUCKET, device="laptop")
    before = keys(s3, "data/")
    with pytest.raises(marker.LockBusy):
        archive_delete.run(deletion, s3=s3, admin_s3=admin(s3), confirmed=True)
    assert keys(s3, "data/") == before
    assert keys(s3, archive_delete.DELETIONS_PREFIX) == []
    held.release()


# Rebuild and merge


def test_rebuild_leaves_deleted_files_out(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> None:
    archived(tmp_path, s3, cat)
    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"])
    archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    # The manifests still list a.jpg; the deletion record leaves it out.
    result = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    with result.catalog as rebuilt:
        assert rebuilt.object_by_key("data/photos/a.jpg", BUCKET) is None
        assert rebuilt.object_by_key("data/photos/b.jpg", BUCKET) is not None
    assert result.deleted == ["data/photos/a.jpg"]
    assert result.missing == []
    assert result.problems == []


def test_another_computers_catalog_drops_the_deleted_file(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    archived(tmp_path, s3, cat)
    other = catalog.open_in_memory()
    other.load_from(cat)  # a second computer, synced before the delete
    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"])
    archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    result = rebuild.rebuild(s3, BUCKET, base=other, base_name="local")
    with result.catalog as merged:
        assert merged.object_by_key("data/photos/a.jpg", BUCKET) is None
    assert result.deleted == ["data/photos/a.jpg"]
    assert result.missing == []


def test_without_a_record_a_gone_file_is_still_missing(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    archived(tmp_path, s3, cat)
    archive_delete.remove_every_version(s3, BUCKET, "data/photos/a.jpg")
    result = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    with result.catalog as rebuilt:
        obj = rebuilt.object_by_key("data/photos/a.jpg", BUCKET)
        assert obj is not None and obj.status == STATUS_MISSING
    assert result.missing == ["data/photos/a.jpg"]


def test_a_record_never_hides_a_file_the_bucket_holds(s3: Any) -> None:
    s3.put_object(
        Bucket=BUCKET,
        Key="_deletions/20261218T090000Z-abcdef.json",
        Body=json.dumps({"kind": deletions.KIND, "objects": [{"key": "data/p/x.jpg"}]}),
    )
    s3.put_object(Bucket=BUCKET, Key="_deletions/bad.json", Body=b"not json")
    s3.put_object(Bucket=BUCKET, Key="_deletions/list.json", Body=b"[1]")
    found, problems = deletions.deleted_keys(s3, BUCKET)
    assert found == {"data/p/x.jpg"}
    assert sorted(problems) == [
        "_deletions/bad.json: not a valid deletion record",
        "_deletions/list.json: not a valid deletion record",
    ]


# The catalog


def test_remove_object_keeps_the_batch_and_refuses_read_only(tmp_path: Path, s3: Any) -> None:
    folder = tmp_path / "photos"
    photo(folder / "a.jpg", (64, 64))
    with catalog.open_catalog(tmp_path / "app") as cat:
        archive_folder(folder, s3, cat)
        obj = cat.object_by_key("data/photos/a.jpg", BUCKET)
        assert obj is not None and obj.batch_id is not None
        cat.remove_object(obj.id)
        assert cat.object_by_id(obj.id) is None
        assert cat.batch(obj.batch_id) is not None
        with pytest.raises(catalog.CatalogError):
            cat.remove_object(obj.id)
    with catalog.open_read_only(tmp_path / "app") as cat, pytest.raises(catalog.CatalogError):
        cat.remove_object(1)


# The admin role


def test_admin_client_assumes_the_admin_role() -> None:
    with mock_aws():
        connection = auth.connect(settings=config.Settings(region=REGION))
        calls: list[dict[str, Any]] = []
        real = connection.sign_in_session

        class Recording:
            def client(self, service: str, **kwargs: Any) -> Any:
                sts = real.client(service, **kwargs) if real else None

                class Sts:
                    def assume_role(self, **params: Any) -> Any:
                        calls.append(params)
                        return sts.assume_role(**params)  # type: ignore[union-attr]

                return Sts()

        from dataclasses import replace

        fake = replace(connection, sign_in_session=Recording())  # type: ignore[arg-type]
        client = auth.admin_client(fake)
        assert client.meta.service_model.service_name == "s3"
        assert calls[0]["RoleArn"] == "arn:aws:iam::123456789012:role/IceDepotAdmin"


def test_admin_client_refused_says_mfa() -> None:
    with mock_aws():
        connection = auth.connect(settings=config.Settings(region=REGION))

        class Refusing:
            def client(self, *_: Any, **__: Any) -> Any:
                class Sts:
                    def assume_role(self, **_: Any) -> Any:
                        raise ClientError({"Error": {"Code": "AccessDenied"}}, "AssumeRole")

                    def list_user_tags(self, **_: Any) -> Any:
                        return {"Tags": [{"Key": delete_limit.TAG, "Value": "7"}]}

                return Sts()

        from dataclasses import replace

        user = auth.Identity("123456789012", "arn:aws:iam::123456789012:user/icedepot")
        fake = replace(connection, sign_in_session=Refusing(), identity=user)  # type: ignore[arg-type]
        with pytest.raises(auth.AdminNeedsMfa, match="MFA in the last 7 days") as raised:
            auth.admin_client(fake)
        assert str(raised.value) == raised.value.text
    with pytest.raises(auth.AdminUnavailable, match="Not signed in"):
        auth.admin_client(auth.Connection(auth.SignIn.NOT_SIGNED_IN, REGION))


# Planted thumbnail records (M5/M6 audit, H1)


def test_planted_thumbnail_keys_are_named_and_kept(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    a = found["a.jpg"]
    standard = {t.variant: t.key for t in cat.thumbs_for(a.id)}
    cat.add_thumb(a.id, "s256", "data/photos/b.jpg", 1)  # replaces the real s256 row
    cat.add_thumb(a.id, "x1", "_deletions/x.json", 1)  # a variant IceDepot does not make
    b_versions = keys(s3, "data/photos/b.jpg")
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    [item] = deletion.items
    assert "data/photos/b.jpg" not in item.thumbs
    assert set(item.thumbs) == {key for variant, key in standard.items() if variant != "s256"}
    assert sorted(item.refused) == ["_deletions/x.json", "data/photos/b.jpg"]
    lines = archive_delete.summary_lines(deletion)
    assert "  not deleted: data/photos/b.jpg is recorded as its thumbnail but is not one" in lines
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.deleted == [a.key]
    assert keys(s3, "data/photos/b.jpg") == b_versions
    assert cat.object_by_key("data/photos/b.jpg", BUCKET) is not None


def test_summary_plural() -> None:
    assert archive_delete.things(1) == "1 thumbnail or preview"
    assert archive_delete.things(3) == "3 thumbnails or previews"


def _forged(deletion: archive_delete.DeletePlan, **changes: Any) -> archive_delete.DeletePlan:
    item = dataclasses.replace(deletion.items[0], **changes)
    return dataclasses.replace(deletion, items=(item,))


@pytest.mark.parametrize(
    "changes",
    [
        {"key": "data/photos/b.jpg"},
        {"key": "_manifests/x.jsonl.gz"},
        {"key": "data/"},
        {"size": 1},
        {"sha256": "0" * 64},
    ],
)
def test_a_catalog_changed_since_the_plan_stops_before_anything_is_written(
    tmp_path: Path, s3: Any, cat: catalog.Catalog, changes: dict[str, Any]
) -> None:
    found = archived(tmp_path, s3, cat)
    before = keys(s3)
    deletion = _forged(archive_delete.plan(cat, BUCKET, [found["a.jpg"].key]), **changes)
    with pytest.raises(
        archive_delete.DeleteError, match=r"the catalog changed since the plan.*Nothing was deleted"
    ):
        archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3) == before  # no deletion record either
    assert cat.object_by_key(found["a.jpg"].key, BUCKET) == found["a.jpg"]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"key": "data/photos/b.jpg"}, "does not match the catalog"),
        ({"key": "_manifests/x.jsonl.gz"}, "is not an archived file under data/"),
        ({"key": "data/"}, "is not an archived file under data/"),
        ({"thumbs": ("data/photos/b.jpg",)}, "is not a thumbnail or preview"),
        ({"thumbs": ("_thumbs/aa/other/s256.webp",)}, "is not a thumbnail or preview"),
        ({"size": 1}, "does not match the catalog"),
        ({"sha256": "0" * 64}, "is not a thumbnail or preview"),
    ],
)
def test_checks(
    tmp_path: Path,
    s3: Any,
    cat: catalog.Catalog,
    changes: dict[str, Any],
    message: str,
) -> None:
    found = archived(tmp_path, s3, cat)
    deletion = _forged(archive_delete.plan(cat, BUCKET, [found["a.jpg"].key]), **changes)
    with pytest.raises(archive_delete.DeleteError, match=message):
        archive_delete.check(deletion, s3)


@pytest.mark.parametrize("thumbs", [("data/photos/b.jpg",), ("_thumbs/aa/other/s256.webp",)])
def test_checks_before_anything_is_written(
    tmp_path: Path, s3: Any, cat: catalog.Catalog, thumbs: tuple[str, ...]
) -> None:
    found = archived(tmp_path, s3, cat)
    before = keys(s3)
    deletion = _forged(archive_delete.plan(cat, BUCKET, [found["a.jpg"].key]), thumbs=thumbs)
    with pytest.raises(archive_delete.DeleteError, match=r"not a thumbnail.*Nothing was deleted"):
        archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3) == before  # no deletion record either
    assert cat.object_by_key(found["a.jpg"].key, BUCKET) is not None


def test_object_with_other_content_is_refused(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    s3.put_object(
        Bucket=BUCKET,
        Key=found["a.jpg"].key,
        Body=b"other",
        Metadata={storage.META_SHA256: "1" * 64},
    )
    deletion = archive_delete.plan(cat, BUCKET, [found["a.jpg"].key])
    before = keys(s3)
    with pytest.raises(archive_delete.DeleteError, match="does not match the catalog"):
        archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3) == before


def test_a_sync_after_the_plan_changes_the_ids(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    """A sync while the person confirms brings another computer's records, with other ids."""
    found = archived(tmp_path, s3, cat)
    a, b = found["a.jpg"], found["b.jpg"]
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    with swapped_ids(cat, BUCKET, a.id, b.id) as other:
        cat.replace_bucket(other, BUCKET)
    moved = cat.object_by_key(a.key, BUCKET)
    assert moved is not None and moved.id == b.id
    b_versions = keys(s3, b.key)
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.deleted == [a.key] and result.failed is None
    assert cat.object_by_key(a.key, BUCKET) is None
    kept = cat.object_by_key(b.key, BUCKET)
    assert kept is not None and kept.status == STATUS_VERIFIED
    assert kept.sha256 == b.sha256
    assert keys(s3, b.key) == b_versions
    assert "a.jpg" not in safe_names(tmp_path, cat)


def test_thumbnails_shared_since_the_plan_stay(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    a = found["a.jpg"]
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    thumbs = deletion.items[0].thumbs
    assert thumbs
    cat.add_object(  # recorded by a sync while the person confirms
        bucket=BUCKET,
        key="data/other/a.jpg",
        collection="other",
        rel_path="a.jpg",
        size=a.size,
        sha256=a.sha256,
        mtime_ns=1,
        status=STATUS_VERIFIED,
    )
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.deleted == [a.key] and result.thumbs_removed == 0
    for key in thumbs:
        assert keys(s3, key) != []


def test_object_that_cannot_be_checked(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> None:
    found = archived(tmp_path, s3, cat)
    before = keys(s3)

    class Offline:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def head_object(self, **_: Any) -> None:
            raise ClientError({"Error": {"Code": "AccessDenied"}}, "HeadObject")

    deletion = archive_delete.plan(cat, BUCKET, [found["a.jpg"].key])
    with pytest.raises(archive_delete.DeleteError, match="could not be checked"):
        archive_delete.delete(deletion, s3=Offline(), admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3) == before


def test_object_without_current_version_passes_the_checks(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    a = found["a.jpg"]
    s3.delete_object(Bucket=BUCKET, Key=a.key)  # only a delete marker on top
    cat.set_status(a.id, STATUS_MISSING)
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.deleted == [a.key]
    assert keys(s3, a.key) == []


def test_planted_key_through_a_downloaded_snapshot(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    """The audit's scenario: a second computer with the same everyday sign-in plants
    ``data/photos/b.jpg`` as a thumbnail of a.jpg and syncs; this computer syncs, then
    deletes a.jpg only."""
    one, two = tmp_path / "app", tmp_path / "two"
    found = archived(tmp_path, s3, cat)
    assert sync.sync(s3, BUCKET, folder=one, device="one").action is sync.Action.UPLOADED
    assert sync.sync(s3, BUCKET, folder=two, device="two").action is sync.Action.DOWNLOADED
    with catalog.open_catalog(two) as other:
        planted = other.object_by_key("data/photos/a.jpg", BUCKET)
        assert planted is not None
        other.add_thumb(planted.id, "s256", "data/photos/b.jpg", 1)
    assert sync.sync(s3, BUCKET, folder=two, device="two").action is sync.Action.UPLOADED
    downloaded = sync.sync(s3, BUCKET, folder=one, device="one")
    assert downloaded.action is sync.Action.DOWNLOADED
    assert downloaded.warnings == [
        "Thumbnail record with an unexpected key, not kept: "
        "data/photos/a.jpg: s256 data/photos/b.jpg"
    ]
    a = cat.object_by_key("data/photos/a.jpg", BUCKET)
    assert a is not None
    assert "data/photos/b.jpg" not in [t.key for t in cat.thumbs_for(a.id)]
    b_versions = keys(s3, "data/photos/b.jpg")
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3, "data/photos/b.jpg") == b_versions
    assert found["b.jpg"].key in [o.key for o in cat.all_objects()]


def test_planted_key_through_a_manifest(tmp_path: Path, s3: Any, cat: catalog.Catalog) -> None:
    found = archived(tmp_path, s3, cat)
    a = found["a.jpg"]
    line = {
        "type": "object",
        "key": a.key,
        "collection": a.collection,
        "rel_path": a.rel_path,
        "size": a.size,
        "sha256": a.sha256,
        "mtime_ns": a.mtime_ns,
        "thumbs": [{"variant": "s256", "key": "data/photos/b.jpg", "bytes": 1}],
    }
    body = storage.gzip_bytes((json.dumps(line) + "\n").encode())
    s3.put_object(Bucket=BUCKET, Key="_manifests/0-x.jsonl.gz", Body=body, IfNoneMatch="*")
    rebuilt = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    assert any("unexpected key" in problem for problem in rebuilt.problems)
    with rebuilt.catalog as fresh:
        assert cat.replace_bucket(fresh, BUCKET) == []
    a_now = cat.object_by_key(a.key, BUCKET)
    assert a_now is not None
    assert "data/photos/b.jpg" not in [t.key for t in cat.thumbs_for(a_now.id)]
    b_versions = keys(s3, "data/photos/b.jpg")
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3, "data/photos/b.jpg") == b_versions


def test_object_without_its_sha256_is_refused(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    a = found["a.jpg"]
    body = (tmp_path / "photos" / "a.jpg").read_bytes()
    # Same bytes and size, but no icedepot-sha256: IceDepot cannot tell it is its file.
    s3.put_object(Bucket=BUCKET, Key=a.key, Body=body)
    before = keys(s3)
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    with pytest.raises(archive_delete.DeleteError, match="does not match the catalog"):
        archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert keys(s3) == before


# A run that stops part way (M5/M6 audit, M2)


def safe_names(tmp_path: Path, cat: catalog.Catalog) -> list[str]:
    listing = scanner.scan(tmp_path / "photos")
    found = report.build(listing, "photos", cat, BUCKET)
    return sorted(item.rel_path for item in found.safe)


def test_a_refused_thumbnail_is_left_and_the_run_goes_on(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    found = archived(tmp_path, s3, cat)
    a_thumbs = [t.key for t in cat.thumbs_for(found["a.jpg"].id)]

    class RefusingThumbs:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> Any:
            wanted = kwargs["Delete"]["Objects"]
            kept = [one for one in wanted if one["Key"] != a_thumbs[0]]
            if kept:
                s3.delete_objects(**{**kwargs, "Delete": {"Objects": kept}})
            if kept == wanted:
                return {}
            return {"Errors": [{"Code": "SlowDown", "Key": a_thumbs[0]}]}

    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg", "data/photos/b.jpg"])
    result = archive_delete.delete(
        deletion, s3=s3, admin_s3=RefusingThumbs(), cat=cat, confirmed=True
    )
    assert result.deleted == ["data/photos/a.jpg", "data/photos/b.jpg"]
    assert result.failed is None
    assert len(result.leftovers) == 1
    assert result.leftovers[0].startswith(f"{a_thumbs[0]}: S3 refused to delete it")
    assert keys(s3, a_thumbs[0]) != []
    assert keys(s3, "data/") == []
    assert cat.object_by_key("data/photos/a.jpg", BUCKET) is None
    assert cat.object_by_key("data/photos/b.jpg", BUCKET) is None
    assert result.changed


def test_catalog_failure_after_the_original_is_gone(
    tmp_path: Path, s3: Any, cat: catalog.Catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = archived(tmp_path, s3, cat)
    assert "a.jpg" in safe_names(tmp_path, cat)

    def refuse(_object_ids: Any) -> None:
        raise catalog.CatalogError("The disk is full.")

    monkeypatch.setattr(cat, "remove_objects", refuse)
    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg", "data/photos/b.jpg"])
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.deleted == ["data/photos/a.jpg"]
    assert result.failed is not None
    assert "deleted from the bucket, but its catalog records could not be removed" in result.failed
    assert result.not_done == ["data/photos/b.jpg"]
    assert result.changed
    a_thumbs = deletion.items[0].thumbs
    assert a_thumbs
    assert result.leftovers == [
        f"{thumb}: not deleted, because the records of data/photos/a.jpg could not be removed"
        for thumb in a_thumbs
    ]
    a = cat.object_by_key("data/photos/a.jpg", BUCKET)
    assert a is not None and a.status == STATUS_MISSING
    assert keys(s3, "data/photos/a.jpg") == []
    # Not safe to delete any more, and the next archive run uploads it again.
    assert "a.jpg" not in safe_names(tmp_path, cat)
    hashes = scanner.hash_files(scanner.scan(tmp_path / "photos"))
    again = plan.build_plan(hashes, "photos", cat, bucket=BUCKET)
    entry = next(e for e in again.entries if e.file.file.rel_path == "a.jpg")
    assert entry.action is plan.Action.UPLOAD and entry.key == found["a.jpg"].key


def test_partly_deleted_original_stays_missing(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    archived(tmp_path, s3, cat)

    class DeletesThenRefuses:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> Any:
            s3.delete_objects(**kwargs)
            return {"Errors": [{"Code": "InternalError", "Key": "x"}]}

    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"])
    result = archive_delete.delete(
        deletion, s3=s3, admin_s3=DeletesThenRefuses(), cat=cat, confirmed=True
    )
    assert result.deleted == []
    assert result.partly == ["data/photos/a.jpg"]
    assert result.failed is not None and "may be partly deleted" in result.failed
    a = cat.object_by_key("data/photos/a.jpg", BUCKET)
    assert a is not None and a.status == STATUS_MISSING
    assert "a.jpg" not in safe_names(tmp_path, cat)


def test_interrupted_after_the_original_is_gone(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    """Ctrl+C between the original and the catalog records: never recorded verified."""
    archived(tmp_path, s3, cat)

    class Interrupted:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> Any:
            s3.delete_objects(**kwargs)
            raise KeyboardInterrupt

    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"])
    with pytest.raises(KeyboardInterrupt):
        archive_delete.delete(deletion, s3=s3, admin_s3=Interrupted(), cat=cat, confirmed=True)
    a = cat.object_by_key("data/photos/a.jpg", BUCKET)
    assert a is not None and a.status == STATUS_MISSING
    assert "a.jpg" not in safe_names(tmp_path, cat)


def test_a_run_stopped_part_way_saves_a_snapshot(tmp_path: Path, s3: Any) -> None:
    with catalog.open_catalog() as cat:
        archived(tmp_path, s3, cat)
        deletion = archive_delete.plan(cat, BUCKET, ["data/photos/a.jpg"])

    class DeletesThenRefuses:
        def __getattr__(self, name: str) -> Any:
            return getattr(s3, name)

        def delete_objects(self, **kwargs: Any) -> Any:
            s3.delete_objects(**kwargs)
            return {"Errors": [{"Code": "InternalError", "Key": "x"}]}

    outcome = archive_delete.run(deletion, s3=s3, admin_s3=DeletesThenRefuses(), confirmed=True)
    assert outcome.result.deleted == [] and outcome.result.partly == ["data/photos/a.jpg"]
    assert outcome.saved is not None
    with snapshot.read(s3, BUCKET, outcome.saved.key) as saved:
        found = saved.object_by_key("data/photos/a.jpg", BUCKET)
        assert found is not None and found.status == STATUS_MISSING


def test_previews_of_every_size_sync_and_are_deleted(
    tmp_path: Path, s3: Any, cat: catalog.Catalog
) -> None:
    """An archive with a 1600 px preview of an earlier version beside the 512 px one made
    now, and a 10-second clip beside a 5-second one: a sync keeps them all, and a delete
    removes every one of them."""
    one, two = tmp_path / "app", tmp_path / "two"
    found = archived(tmp_path, s3, cat)
    a = found["a.jpg"]
    assert media.P512 in [t.variant for t in cat.thumbs_for(a.id)]
    for variant in (media.P1600, media.CLIP_5S, media.CLIP_10S):
        key = storage.thumbnail_key(a.sha256, variant)
        s3.put_object(Bucket=BUCKET, Key=key, Body=b"earlier", IfNoneMatch="*")
        cat.add_thumb(a.id, variant, key, 7)
    assert sync.sync(s3, BUCKET, folder=one, device="one").action is sync.Action.UPLOADED
    downloaded = sync.sync(s3, BUCKET, folder=two, device="two")
    assert downloaded.action is sync.Action.DOWNLOADED
    assert downloaded.warnings == []
    with catalog.open_read_only(two) as other:
        there = other.object_by_key(a.key, BUCKET)
        assert there is not None
        assert {t.variant for t in other.thumbs_for(there.id)} == {
            media.GRID,
            media.P512,
            media.P1600,
            media.CLIP_5S,
            media.CLIP_10S,
        }
    thumbs = [t.key for t in cat.thumbs_for(a.id)]
    deletion = archive_delete.plan(cat, BUCKET, [a.key])
    assert deletion.items[0].refused == ()
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.thumbs_removed == len(thumbs) == 5
    for thumb in thumbs:
        assert keys(s3, thumb) == []


# Live Photos (M5/M6 audit, L2)


def live_photo(s3: Any, cat: catalog.Catalog) -> None:
    for name, kind in (("IMG_1.jpg", media.PHOTO), ("IMG_1.mov", media.VIDEO)):
        body = name.encode()
        sha = hashlib.sha256(body).hexdigest()
        key = f"data/photos/{name}"
        s3.put_object(Bucket=BUCKET, Key=key, Body=body, Metadata={storage.META_SHA256: sha})
        found = cat.add_object(
            bucket=BUCKET,
            key=key,
            collection="photos",
            rel_path=name,
            size=len(body),
            sha256=sha,
            mtime_ns=0,
            status=STATUS_VERIFIED,
        )
        duration = 2.9 if kind == media.VIDEO else None
        cat.set_media(found.id, media.Media(kind=kind, duration_s=duration))


def test_a_live_photo_goes_with_its_video(s3: Any, cat: catalog.Catalog) -> None:
    live_photo(s3, cat)
    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/IMG_1.jpg"], now=NOW)
    assert [(one.key, one.live_of) for one in deletion.items] == [
        ("data/photos/IMG_1.jpg", ""),
        ("data/photos/IMG_1.mov", "photos/IMG_1.jpg"),
    ]
    lines = archive_delete.summary_lines(deletion)
    assert "  the video of the Live Photo photos/IMG_1.jpg, deleted with it" in lines
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.deleted == ["data/photos/IMG_1.jpg", "data/photos/IMG_1.mov"]
    assert keys(s3, "data/") == []


def test_both_named_or_the_video_alone(s3: Any, cat: catalog.Catalog) -> None:
    live_photo(s3, cat)
    both = ["data/photos/IMG_1.mov", "data/photos/IMG_1.jpg"]
    named = archive_delete.plan(cat, BUCKET, both, now=NOW)
    assert [(one.key, one.live_of) for one in named.items] == [(key, "") for key in both]
    alone = archive_delete.plan(cat, BUCKET, both[:1], now=NOW)
    assert [one.key for one in alone.items] == both[:1]


def test_an_unrelated_video_never_goes_with_a_photo(s3: Any, cat: catalog.Catalog) -> None:
    """Records from the bucket that call another file the video of a photo."""
    live_photo(s3, cat)
    body = b"an unrelated video"
    sha = hashlib.sha256(body).hexdigest()
    other_key = "data/family/party.mov"
    s3.put_object(Bucket=BUCKET, Key=other_key, Body=body, Metadata={storage.META_SHA256: sha})
    with cat.bucket_copy(BUCKET) as incoming:
        incoming._db.execute(
            "UPDATE objects SET key = ?, sha256 = ?, size = ? WHERE key = 'data/photos/IMG_1.mov'",
            (other_key, sha, len(body)),
        )
        cat.replace_bucket(incoming, BUCKET)
    deletion = archive_delete.plan(cat, BUCKET, ["data/photos/IMG_1.jpg"], now=NOW)
    assert [one.key for one in deletion.items] == ["data/photos/IMG_1.jpg"]
    result = archive_delete.delete(deletion, s3=s3, admin_s3=admin(s3), cat=cat, confirmed=True)
    assert result.deleted == ["data/photos/IMG_1.jpg"]
    assert len(keys(s3, other_key)) == 1
    # Asked for by itself, the plan points out that the bucket holds it under another name.
    alone = archive_delete.plan(cat, BUCKET, [other_key], now=NOW)
    lines = archive_delete.summary_lines(alone)
    assert f"  check that this is the file you mean: the bucket holds it as {other_key}" in lines


def test_a_live_photo_video_that_stays_is_named(s3: Any, cat: catalog.Catalog) -> None:
    live_photo(s3, cat)
    photo_key, video_key = "data/photos/IMG_1.jpg", "data/photos/IMG_1 (2).mov"

    def kept(*wanted: str) -> list[str]:
        deletion = archive_delete.plan(cat, BUCKET, wanted, now=NOW)
        return [line for line in archive_delete.summary_lines(deletion) if "stays in" in line]

    assert kept(photo_key) == []  # goes with its photo
    cat._db.execute("UPDATE objects SET key = ? WHERE rel_path = 'IMG_1.mov'", (video_key,))
    assert kept(photo_key) == [
        f"  its short video, {video_key}, is not deleted: it stays in the archive"
    ]
    assert kept(photo_key, video_key) == []
    assert kept(video_key) == []
