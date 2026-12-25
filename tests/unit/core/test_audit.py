# SPDX-License-Identifier: Apache-2.0
"""The integrity audit report: specs/integrity-audit. moto and temporary folders."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import (
    archive,
    audit,
    catalog,
    place_delete,
    plan,
    rebuild,
    scanner,
    storage,
)
from icedepot.core.catalog import STATUS_MISSING, STATUS_UPLOADING
from tests.media_fixtures import photo
from tests.s3_checksums import ACCOUNT, BUCKET, REGION, emulate_checksums, make_bucket

SHA = "ab" * 32


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        emulate_checksums(client)
        yield client


def write(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


@pytest.fixture
def cat(tmp_path: Path, s3: Any) -> Iterator[catalog.Catalog]:
    """A folder archived to the bucket: two text files (one with a duplicate) and a photo."""
    folder = tmp_path / "photos"
    write(folder / "a.txt", b"0123456789")
    write(folder / "copy" / "a.txt", b"0123456789")
    write(folder / "b.txt", b"abc")
    photo(folder / "c.jpg", taken="2019:07:14 16:12:33", offset="+07:00")
    opened = catalog.open_catalog(tmp_path / "app")
    hashes = scanner.hash_files(scanner.scan(folder))
    archive_plan = plan.build_plan(hashes, "photos", opened, bucket=BUCKET)
    result = archive.carry_out(
        archive_plan, s3, BUCKET, opened, source=folder, part_size=storage.MIN_PART_SIZE
    )
    assert result.ok
    yield opened
    opened.close()


def versions(s3: Any) -> list[tuple[str, str]]:
    answer = s3.list_object_versions(Bucket=BUCKET)
    found = [(v["Key"], v["VersionId"]) for v in answer.get("Versions", [])]
    found += [(m["Key"], m["VersionId"]) for m in answer.get("DeleteMarkers", [])]
    return sorted(found)


def kinds(result: audit.AuditResult) -> list[tuple[str, str]]:
    return [(finding.kind.name, finding.key) for finding in result.findings]


def manifest_key(cat: catalog.Catalog) -> str:
    return storage.manifest_key(next(iter(cat.batch_ids())))


def remove(s3: Any, key: str) -> None:
    """Remove every version of a key, as if it were deleted outside IceDepot."""
    answer = s3.list_object_versions(Bucket=BUCKET, Prefix=key)
    for version in answer.get("Versions", []) + answer.get("DeleteMarkers", []):
        if version["Key"] == key:
            s3.delete_object(Bucket=BUCKET, Key=key, VersionId=version["VersionId"])


def thumb_keys(s3: Any) -> list[str]:
    answer = s3.list_objects_v2(Bucket=BUCKET, Prefix=storage.THUMBS_PREFIX)
    return [item["Key"] for item in answer.get("Contents", [])]


def test_clean_archive_reports_nothing_and_changes_nothing(cat: catalog.Catalog, s3: Any) -> None:
    before_versions = versions(s3)
    before_catalog = cat.image()
    result = audit.audit(s3, BUCKET, cat)
    assert result.findings == []
    assert result.clean
    assert result.bucket_objects == 3
    assert result.catalog_objects == 3
    assert result.manifests == 1
    assert result.manifest_objects == 3
    assert result.thumbnails == len(thumb_keys(s3)) > 0
    assert result.summary() == (
        "No problem found: the bucket, the catalog and the manifests agree."
    )
    assert result.hints == []
    assert versions(s3) == before_versions
    assert cat.image() == before_catalog


def test_object_gone_from_the_bucket(cat: catalog.Catalog, s3: Any) -> None:
    remove(s3, "data/photos/b.txt")
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [("not_in_bucket", "data/photos/b.txt")]
    assert result.findings[0].detail == f"listed in {manifest_key(cat)}"
    assert not result.clean
    assert result.hints == [audit.HINT_MISSING]
    assert result.summary() == "1 problem found, 0 notes."


def test_empty_catalog_lags_behind_the_bucket(
    cat: catalog.Catalog, s3: Any, tmp_path: Path
) -> None:
    with catalog.open_catalog(tmp_path / "other") as empty:
        result = audit.audit(s3, BUCKET, empty)
    assert {name for name, _ in kinds(result)} == {"not_in_catalog"}
    assert len(result.findings) == 3
    assert result.hints == [audit.HINT_SYNC]
    assert all(f.detail == f"listed in {manifest_key(cat)}" for f in result.findings)


def test_object_put_outside_icedepot(cat: catalog.Catalog, s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="data/photos/stray.txt", Body=b"stray")
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [("not_in_catalog", "data/photos/stray.txt")]
    assert result.findings[0].detail == "in no manifest"


def test_size_and_storage_class_differ_from_the_catalog(cat: catalog.Catalog, s3: Any) -> None:
    cat._write("UPDATE objects SET size = 99 WHERE key = ?", ("data/photos/b.txt",))
    cat._write(
        "UPDATE objects SET storage_class = 'STANDARD' WHERE key = ?", ("data/photos/a.txt",)
    )
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [
        ("mismatch", "data/photos/a.txt"),
        ("mismatch", "data/photos/b.txt"),
    ]
    a, b = result.findings
    assert a.detail == "storage class STANDARD in the catalog, DEEP_ARCHIVE in the bucket"
    assert b.detail == "size 99 in the catalog, 3 in the bucket"


def test_hash_path_and_time_differ_from_the_manifest(cat: catalog.Catalog, s3: Any) -> None:
    cat._write(
        "UPDATE objects SET sha256 = ?, rel_path = 'moved.txt', mtime_ns = 1, "
        "s3_checksum = 'AAAAAAAAAAA=' WHERE key = ?",
        (SHA, "data/photos/b.txt"),
    )
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [("mismatch", "data/photos/b.txt")]
    detail = result.findings[0].detail
    assert "SHA-256 differs between the catalog and the manifest" in detail
    assert "CRC64NVME checksum differs" in detail
    assert "path photos/moved.txt in the catalog, photos/b.txt in the manifest" in detail
    assert "modified time differs" in detail


def test_damaged_manifest_does_not_stop_the_audit(cat: catalog.Catalog, s3: Any) -> None:
    s3.put_object(Bucket=BUCKET, Key="_manifests/broken.jsonl.gz", Body=b"not gzip")
    s3.put_object(Bucket=BUCKET, Key="data/photos/stray.txt", Body=b"stray")
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [
        ("not_in_catalog", "data/photos/stray.txt"),
        ("manifest", "_manifests/broken.jsonl.gz"),
    ]
    assert result.findings[1].detail.startswith("not a valid manifest")
    assert result.manifests == 2


def test_bad_lines_and_duplicate_keys_in_manifests(cat: catalog.Catalog, s3: Any) -> None:
    body = s3.get_object(Bucket=BUCKET, Key=manifest_key(cat))["Body"].read()
    lines = storage.read_manifest(body)
    first = next(line for line in lines if line["type"] == "object")
    data = gzip.compress(
        (json.dumps(first) + "\n" + json.dumps({"type": "object", "key": 5}) + "\n").encode()
    )
    s3.put_object(Bucket=BUCKET, Key="_manifests/20991231T000000Z-aaaaaa.jsonl.gz", Body=data)
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [
        ("manifest", "_manifests/20991231T000000Z-aaaaaa.jsonl.gz"),
        ("manifest", first["key"]),
    ]
    assert result.findings[0].detail == "line 2: missing or wrong field"
    assert result.findings[1].detail == (
        f"listed as an object in {manifest_key(cat)} and "
        "_manifests/20991231T000000Z-aaaaaa.jsonl.gz"
    )


def test_manifest_gone(cat: catalog.Catalog, s3: Any) -> None:
    remove(s3, manifest_key(cat))
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [
        ("not_in_manifest", "data/photos/a.txt"),
        ("not_in_manifest", "data/photos/b.txt"),
        ("not_in_manifest", "data/photos/c.jpg"),
        ("alias", "photos/copy/a.txt"),
    ]
    assert result.findings[3].detail == (
        "recorded in the catalog as another path of data/photos/a.txt, in no manifest"
    )


def test_alias_lost_from_the_catalog(cat: catalog.Catalog, s3: Any) -> None:
    cat._write("DELETE FROM aliases", ())
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [("alias", "photos/copy/a.txt")]
    assert result.findings[0].detail == (
        f"listed in {manifest_key(cat)} as another path of data/photos/a.txt, not in the catalog"
    )


def test_thumbnail_missing_and_unused(cat: catalog.Catalog, s3: Any) -> None:
    gone = thumb_keys(s3)[0]
    remove(s3, gone)
    unused = f"_thumbs/cd/{'cd' * 32}/s256.webp"
    s3.put_object(Bucket=BUCKET, Key=unused, Body=b"webp")
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [("thumbnail_missing", gone), ("unused_thumbnail", unused)]
    assert result.clean is False
    assert [f.key for f in result.notes] == [unused]


def test_unfinished_run_is_a_note(cat: catalog.Catalog, s3: Any) -> None:
    remove(s3, manifest_key(cat))
    cat._write("UPDATE batches SET finished_at = NULL, report = NULL", ())
    result = audit.audit(s3, BUCKET, cat)
    assert {name for name, _ in kinds(result)} == {"unfinished"}
    assert len(result.findings) == 3
    assert result.clean
    assert result.summary() == "No problem found, 3 notes."


def test_uploading_object_not_in_the_bucket_is_a_note(cat: catalog.Catalog, s3: Any) -> None:
    obj = cat.object_by_key("data/photos/b.txt", BUCKET)
    assert obj is not None
    cat.set_status(obj.id, STATUS_UPLOADING)
    remove(s3, "data/photos/b.txt")
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [("unfinished", "data/photos/b.txt")]
    assert result.clean


def test_known_missing_and_back_again(cat: catalog.Catalog, s3: Any) -> None:
    for key in ("data/photos/a.txt", "data/photos/b.txt"):
        obj = cat.object_by_key(key, BUCKET)
        assert obj is not None
        cat.set_status(obj.id, STATUS_MISSING)
    remove(s3, "data/photos/b.txt")
    result = audit.audit(s3, BUCKET, cat)
    assert kinds(result) == [
        ("mismatch", "data/photos/a.txt"),
        ("known_missing", "data/photos/b.txt"),
    ]
    assert result.findings[0].detail == "the catalog marks it missing, but the bucket holds it"


def test_manifest_only_after_a_delete(cat: catalog.Catalog, s3: Any, tmp_path: Path) -> None:
    remove(s3, "data/photos/b.txt")
    with catalog.open_catalog(tmp_path / "other") as empty:
        result = audit.audit(s3, BUCKET, empty)
    assert ("manifest_only", "data/photos/b.txt") in kinds(result)
    assert ("alias", "photos/copy/a.txt") not in kinds(result)


def test_objects_recovered_from_metadata_are_notes(cat: catalog.Catalog, s3: Any) -> None:
    remove(s3, manifest_key(cat))
    rebuilt = rebuild.rebuild(s3, BUCKET, use_snapshots=False)
    with rebuilt.catalog:
        assert rebuilt.recovered == 3
        result = audit.audit(s3, BUCKET, rebuilt.catalog)
    assert {name for name, _ in kinds(result)} == {"recovered"}
    assert result.clean


def test_other_buckets_are_ignored(cat: catalog.Catalog, s3: Any) -> None:
    other = f"icedepot-{ACCOUNT}-eu-west-1"
    cat.add_object(
        bucket=other,
        key="data/photos/elsewhere.txt",
        collection="photos",
        rel_path="elsewhere.txt",
        size=1,
        sha256=SHA,
        mtime_ns=1,
        status=catalog.STATUS_VERIFIED,
    )
    assert audit.audit(s3, BUCKET, cat).findings == []


def test_object_check_off_sends_no_head(cat: catalog.Catalog, s3: Any) -> None:
    heads: list[str] = []
    s3.meta.events.register(
        "provide-client-params.s3.HeadObject", lambda params, **_: heads.append(params["Key"])
    )
    result = audit.audit(s3, BUCKET, cat)
    assert heads == []
    assert "objects_checked" not in result.counts()


def test_object_check_clean(cat: catalog.Catalog, s3: Any) -> None:
    before = versions(s3)
    result = audit.audit(s3, BUCKET, cat, check_objects=True)
    assert result.findings == []
    assert result.objects_checked == 3
    assert result.counts()["objects_checked"] == 3
    assert versions(s3) == before


def test_object_check_finds_a_different_hash(cat: catalog.Catalog, s3: Any) -> None:
    s3.put_object(
        Bucket=BUCKET,
        Key="data/photos/plain.txt",
        Body=b"plain",
        Metadata={storage.META_SHA256: SHA},
    )
    s3.put_object(Bucket=BUCKET, Key="data/photos/bare.txt", Body=b"bare")
    cat._write("UPDATE objects SET sha256 = ? WHERE key = ?", (SHA, "data/photos/b.txt"))
    result = audit.audit(s3, BUCKET, cat, check_objects=True)
    found = {(f.kind.name, f.key): f.detail for f in result.findings}
    assert (
        "icedepot-sha256 of the object differs from the catalog"
        in (found[("mismatch", "data/photos/b.txt")])
    )
    assert found[("object_check", "data/photos/bare.txt")] == "has no icedepot-sha256 metadata"
    assert ("not_in_catalog", "data/photos/plain.txt") in found
    assert result.objects_checked == 5


def test_listing_failure_is_an_audit_error(cat: catalog.Catalog, s3: Any) -> None:
    with pytest.raises(audit.AuditError, match="could not be listed"):
        audit.audit(s3, "icedepot-123456789012-nowhere", cat)


def test_report_as_dict(cat: catalog.Catalog, s3: Any) -> None:
    remove(s3, "data/photos/b.txt")
    report = audit.audit(s3, BUCKET, cat).as_dict()
    assert report["bucket"] == BUCKET
    assert report["clean"] is False
    assert report["counts"]["bucket_objects"] == 2
    assert report["problems"] == [
        {
            "kind": "not_in_bucket",
            "key": "data/photos/b.txt",
            "detail": f"listed in {manifest_key(cat)}",
        }
    ]
    assert report["notes"] == []
    json.dumps(report)


def test_clean_after_deletes_and_archiving_again(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What older manifests say of a deleted file, or of a path taken out, is no problem."""
    clock = [datetime(2026, 12, 18, 9, tzinfo=UTC)]
    monkeypatch.setattr("moto.s3.models.utcnow", lambda: clock[0].replace(tzinfo=None))
    app = tmp_path / "app"

    def send(number: int, collection: str, files: dict[str, bytes]) -> None:
        clock.append(clock.pop() + timedelta(seconds=5))
        folder = tmp_path / str(number) / collection
        for name, content in files.items():
            write(folder / name, content)
        with catalog.open_catalog(app) as opened:
            hashes = scanner.hash_files(scanner.scan(folder))
            made = plan.build_plan(hashes, collection, opened, bucket=BUCKET)
            assert archive.carry_out(
                made, s3, BUCKET, opened, source=folder, part_size=storage.MIN_PART_SIZE
            ).ok

    def delete(folder: str) -> None:
        clock.append(clock.pop() + timedelta(seconds=5))
        with catalog.open_catalog(app) as opened:
            wanted = place_delete.plan(opened, BUCKET, folders=[(folder, "")])
        place_delete.run(
            wanted,
            s3=s3,
            admin_s3=s3,
            open_catalog=lambda: catalog.open_catalog(app),
            confirmed=True,
        )

    def problems() -> list[str]:
        with catalog.open_catalog(app) as opened:
            return [found.line() for found in audit.audit(s3, BUCKET, opened).problems]

    monkeypatch.setenv("ICEDEPOT_DATA_DIR", str(app))
    send(1, "family", {"f.txt": b"f"})
    send(1, "phone", {"copy.txt": b"f", "p.txt": b"p"})
    send(1, "trip", {"a.txt": b"old", "b.txt": b"b"})
    send(1, "old", {"a.txt": b"old"})
    assert problems() == []
    delete("phone")  # copy.txt stays, in family
    assert problems() == []
    delete("old")
    delete("trip")
    send(2, "trip", {"a.txt": b"new", "b.txt": b"b"})
    assert problems() == []
    s3.put_object(Bucket=BUCKET, Key="_deletions/x.json", Body=b"{")
    assert problems() == ["_deletions/x.json: not a valid deletion record"]
