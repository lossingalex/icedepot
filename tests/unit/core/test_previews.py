# SPDX-License-Identifier: Apache-2.0
"""Seeing previews without a restore: specs/preview-viewing. moto and temporary folders only."""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import boto3
import pytest
from moto import mock_aws

from icedepot.core import (
    archive,
    catalog,
    media,
    plan,
    preview_cache,
    previews,
    scanner,
    storage,
)
from tests.media_fixtures import photo, video
from tests.s3_checksums import BUCKET, REGION, ChecksumStore, emulate_checksums, make_bucket


@pytest.fixture
def s3() -> Iterator[Any]:
    with mock_aws():
        client = boto3.client("s3", region_name=REGION)
        make_bucket(client)
        yield client


@pytest.fixture
def checksums(s3: Any) -> ChecksumStore:
    return emulate_checksums(s3)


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


def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Counting:
    """``s3_for``: hands out the moto client and counts the calls."""

    def __init__(self, s3: Any) -> None:
        self.s3 = s3
        self.buckets: list[str] = []

    def __call__(self, bucket: str) -> Any:
        self.buckets.append(bucket)
        return self.s3


def test_preview_is_downloaded_once_then_cached(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg", (2000, 1500))
    archive_folder(folder, s3, cat)
    sha = sha_of(jpg)
    root = tmp_path / "cache"
    s3_for = Counting(s3)
    path = previews.fetch(cat, sha, media.P512, s3_for=s3_for, root=root)
    key = storage.thumbnail_key(sha, media.P512)
    assert path == root / sha[:2] / sha / "p512.webp"
    assert path.read_bytes() == s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
    assert s3_for.buckets == [BUCKET]
    # Second time: from the cache, without signing in or calling S3.
    s3_for.s3 = None
    assert previews.fetch(cat, sha, media.P512, s3_for=s3_for, root=root) == path
    assert s3_for.buckets == [BUCKET]
    assert sorted(p.name for p in path.parent.iterdir()) == ["p512.webp"]  # no leftovers


def test_a_cached_copy_of_the_wrong_size_is_left_and_fetched_again(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg", (2000, 1500))
    archive_folder(folder, s3, cat)
    sha = sha_of(jpg)
    root = tmp_path / "cache"
    half = previews.cache_path(root, sha, media.P512)
    half.parent.mkdir(parents=True)
    half.write_bytes(b"half a picture")  # a copy that stopped part way
    path = previews.fetch(cat, sha, media.P512, s3_for=Counting(s3), root=root)
    assert path == root / sha[:2] / sha / "p512.1.webp"
    key = storage.thumbnail_key(sha, media.P512)
    assert path.read_bytes() == s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
    assert half.read_bytes() == b"half a picture"  # left where it is, never replaced
    # Next time the good copy is used, without S3.
    assert previews.fetch(cat, sha, media.P512, s3_for=Counting(None), root=root) == path
    # When every copy the cache may hold is damaged, it says so.
    path.write_bytes(b"damaged too")
    previews.cache_path(root, sha, media.P512, 2).write_bytes(b"and this one")
    with pytest.raises(previews.PreviewError, match="damaged copies"):
        previews.fetch(cat, sha, media.P512, s3_for=Counting(s3), root=root)


def test_an_object_of_another_size_than_recorded_is_refused(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg", (2000, 1500))
    archive_folder(folder, s3, cat)
    sha = sha_of(jpg)
    key = storage.thumbnail_key(sha, media.GRID)
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"another picture")
    root = tmp_path / "cache"
    with pytest.raises(previews.PreviewError, match="the catalog records"):
        previews.fetch(cat, sha, media.GRID, s3_for=Counting(s3), root=root)
    assert not previews.cache_path(root, sha, media.GRID).exists()


def test_best_variant_is_the_largest(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    photo(folder / "a.jpg")
    video(folder / "clip.mp4", (320, 240), 1)
    write_text = folder / "notes.txt"
    write_text.write_bytes(b"text")
    archive_folder(folder, s3, cat)
    best = {
        obj.key.rsplit("/", 1)[-1]: previews.best_variant(cat, obj.id) for obj in cat.all_objects()
    }
    assert best == {"a.jpg": media.P512, "clip.mp4": media.CLIP_5S, "notes.txt": None}
    assert previews.content_type(media.CLIP_5S) == "video/mp4"
    assert previews.content_type(media.P512) == "image/webp"
    # Previews of other sizes and lengths, from earlier versions or other choices.
    by_name = {obj.key.rsplit("/", 1)[-1]: obj for obj in cat.all_objects()}
    cat.add_thumb(by_name["a.jpg"].id, media.P1024, "k1", 1)
    cat.add_thumb(by_name["clip.mp4"].id, media.CLIP_10S, "k2", 1)
    assert previews.best_variant(cat, by_name["a.jpg"].id) == media.P1024
    assert previews.best_variant(cat, by_name["clip.mp4"].id) == media.CLIP_10S
    cat.add_thumb(by_name["a.jpg"].id, media.P1600, "k3", 1)
    assert previews.best_variant(cat, by_name["a.jpg"].id) == media.P1600


def test_clip_download(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    mp4 = video(folder / "clip.mp4", (320, 240), 1)
    archive_folder(folder, s3, cat)
    path = previews.fetch(cat, sha_of(mp4), media.CLIP_5S, s3_for=Counting(s3), root=tmp_path / "c")
    assert path.suffix == ".mp4"
    assert path.read_bytes()[4:8] == b"ftyp"


@pytest.mark.parametrize(
    ("sha", "variant"),
    [("0" * 64, "s256"), ("../etc", "s256"), ("A" * 64, "s256"), ("0" * 64, "original")],
)
def test_unknown_or_invalid_is_not_found(
    tmp_path: Path, cat: catalog.Catalog, sha: str, variant: str
) -> None:
    def never(bucket: str) -> Any:
        raise AssertionError("S3 must not be called")

    with pytest.raises(previews.NotFound):
        previews.fetch(cat, sha, variant, s3_for=never, root=tmp_path / "c")


def test_other_bucket_is_reported(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    archive_folder(folder, s3, cat)

    def other(bucket: str) -> Any:
        raise previews.OtherBucket(bucket, "icedepot-other-123456789012")

    with pytest.raises(previews.OtherBucket, match=BUCKET):
        previews.fetch(cat, sha_of(jpg), media.GRID, s3_for=other, root=tmp_path / "c")


def test_object_missing_from_the_bucket(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    archive_folder(folder, s3, cat)
    sha = sha_of(jpg)
    s3.delete_object(Bucket=BUCKET, Key=storage.thumbnail_key(sha, media.GRID))
    root = tmp_path / "c"
    with pytest.raises(previews.NotFound):
        previews.fetch(cat, sha, media.GRID, s3_for=Counting(s3), root=root)
    assert not previews.cache_path(root, sha, media.GRID).exists()


def test_only_thumbs_keys_are_downloaded(tmp_path: Path, s3: Any) -> None:
    with pytest.raises(previews.PreviewError, match="not a thumbnail"):
        previews.download(s3, BUCKET, "data/photos/a.jpg", tmp_path / "a.webp")
    assert not (tmp_path / "a.webp").exists()


def test_too_large_object_is_refused(
    tmp_path: Path, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(previews, "MAX_BYTES", 4)
    key = storage.thumbnail_key("0" * 64, media.GRID)
    s3.put_object(Bucket=BUCKET, Key=key, Body=b"too large")
    target = tmp_path / "c" / "s256.webp"
    with pytest.raises(previews.PreviewError, match="larger"):
        previews.download(s3, BUCKET, key, target)
    assert not target.exists()


def test_a_good_later_copy_is_used_when_the_damaged_one_is_gone(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg", (2000, 1500))
    archive_folder(folder, s3, cat)
    sha = sha_of(jpg)
    root = tmp_path / "cache"
    first = previews.fetch(cat, sha, media.P512, s3_for=Counting(s3), root=root)
    second = previews.cache_path(root, sha, media.P512, 1)
    second.write_bytes(first.read_bytes())
    first.unlink()
    nobody = Counting(None)
    assert previews.fetch(cat, sha, media.P512, s3_for=nobody, root=root) == second
    assert nobody.buckets == []


def test_a_shown_copy_is_marked_as_used_and_only_a_download_is_reported(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    archive_folder(folder, s3, cat)
    sha = sha_of(jpg)
    root = tmp_path / "cache"
    sizes: list[int] = []
    path = previews.fetch(cat, sha, media.GRID, s3_for=Counting(s3), root=root, saved=sizes.append)
    assert sizes == [path.stat().st_size]
    os.utime(path, (1e9, 1e9))
    previews.fetch(cat, sha, media.GRID, s3_for=Counting(None), root=root, saved=sizes.append)
    assert len(sizes) == 1
    assert abs(path.stat().st_mtime - time.time()) < 60


def test_a_copy_removed_at_the_moment_it_is_shown_is_downloaded_again(
    tmp_path: Path,
    s3: Any,
    checksums: ChecksumStore,
    cat: catalog.Catalog,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    archive_folder(folder, s3, cat)
    root = tmp_path / "cache"
    first = previews.fetch(cat, sha_of(jpg), media.GRID, s3_for=Counting(s3), root=root)
    mark = preview_cache.mark_used

    def just_removed(path: Path) -> bool:
        path.unlink()  # room is made between the look at the copy and its mark
        return mark(path)

    monkeypatch.setattr(preview_cache, "mark_used", just_removed)
    path = previews.fetch(cat, sha_of(jpg), media.GRID, s3_for=Counting(s3), root=root)
    assert path == first and path.is_file()


def test_the_folder_is_made_again_when_it_went_away(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Making room removes empty folders, also the one a download is about to use."""
    parent = tmp_path / "ab" / ("ab" * 32)
    mkdir = Path.mkdir
    made: list[Path] = []

    def then_removed(path: Path, *args: Any, **kwargs: Any) -> None:
        mkdir(path, *args, **kwargs)
        if path == parent:
            made.append(path)
            if len(made) == 1:
                path.rmdir()

    monkeypatch.setattr(Path, "mkdir", then_removed)
    with previews._temporary_folder(parent) as folder:
        assert Path(folder).parent == parent
    assert len(made) > 1


def test_a_cache_folder_that_cannot_be_made_is_a_preview_error(tmp_path: Path) -> None:
    (tmp_path / "file").write_text("not a folder")
    with pytest.raises(previews.PreviewError, match="cannot be made"):
        previews._temporary_folder(tmp_path / "file" / "ab")


def test_catalog_stored_thumb_needs_a_verified_object(
    tmp_path: Path, s3: Any, checksums: ChecksumStore, cat: catalog.Catalog
) -> None:
    folder = tmp_path / "photos"
    jpg = photo(folder / "a.jpg")
    archive_folder(folder, s3, cat)
    found = cat.stored_thumb(sha_of(jpg), media.GRID)
    assert found is not None
    bucket, thumb = found
    assert bucket == BUCKET
    assert thumb.key == storage.thumbnail_key(sha_of(jpg), media.GRID)
    assert cat.stored_thumb(sha_of(jpg), media.CLIP_5S) is None
    assert cat.stored_thumb("0" * 64, media.GRID) is None


def test_a_cache_path_never_leaves_the_cache(tmp_path: Path) -> None:
    assert previews.cache_path(tmp_path, "ab" * 32, media.GRID).is_relative_to(tmp_path)
    with pytest.raises(previews.NotFound):
        previews.cache_path(tmp_path, "../../outside", media.GRID)
