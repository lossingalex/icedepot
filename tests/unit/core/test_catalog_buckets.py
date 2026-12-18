# SPDX-License-Identifier: Apache-2.0
"""One bucket's part of the catalog, and replacing one bucket's records: specs/catalog."""

from __future__ import annotations

import pytest

from icedepot.core import catalog, media

A = "icedepot-123456789012-eu-west-1"
X = "icedepot-123456789012-us-east-1"


def put(cat: catalog.Catalog, bucket: str, name: str, *, batch: str | None = None) -> int:
    """Record a verified photo with an alias, media and a thumbnail; returns its id."""
    if batch is not None and cat.batch(batch) is None:
        cat.start_batch(batch, "/photos", "p", bucket)
    found = cat.add_object(
        bucket=bucket,
        key=f"data/p/{name}",
        collection="p",
        rel_path=name,
        size=3,
        sha256=(name.encode().hex() * 64)[:64],
        mtime_ns=1,
        status=catalog.STATUS_VERIFIED,
        batch_id=batch,
    )
    cat.add_alias(found.id, "q", name, batch_id=batch, mtime_ns=2)
    cat.set_media(found.id, media.Media(media.PHOTO, captured_at="2019-05-01T10:00:00"))
    cat.add_thumb(found.id, "s256", f"_thumbs/{name}/s256.webp", 10)
    return found.id


def keys(cat: catalog.Catalog, bucket: str | None = None) -> list[str]:
    return sorted(o.key for o in cat.all_objects() if bucket is None or o.bucket == bucket)


def test_bucket_copy_holds_one_bucket() -> None:
    with catalog.open_in_memory() as cat:
        a = put(cat, A, "a.jpg", batch="20190501T100000Z-aaaa")
        put(cat, X, "x.jpg", batch="20190501T100000Z-xxxx")
        with cat.bucket_copy(A) as copy:
            assert keys(copy) == ["data/p/a.jpg"]
            [obj] = copy.all_objects()
            assert obj.id == a
            assert copy.has_alias(a, "q", "a.jpg")
            assert copy.media_for(a) is not None
            assert [t.variant for t in copy.thumbs_for(a)] == ["s256"]
            assert copy.batch_ids() == {"20190501T100000Z-aaaa"}
            assert copy.object_count(X) == 0
        assert cat.object_count(A) == 1 and cat.object_count() == 2
        assert cat.holds_bucket(X) and not cat.holds_bucket("icedepot-123456789012-eu-west-3")


def test_bucket_image_ignores_other_buckets() -> None:
    with catalog.open_in_memory() as cat:
        put(cat, A, "a.jpg")
        put(cat, X, "x.jpg")
        before = cat.bucket_image(A)
        put(cat, X, "y.jpg")
        assert cat.bucket_image(A) == before
        put(cat, A, "b.jpg")
        assert cat.bucket_image(A) != before
        with catalog.from_image(cat.bucket_image(A)) as copy:
            assert keys(copy) == ["data/p/a.jpg", "data/p/b.jpg"]


def test_replace_bucket_keeps_other_buckets() -> None:
    with catalog.open_in_memory() as local, catalog.open_in_memory() as other:
        put(local, A, "a.jpg", batch="20190501T100000Z-aaaa")
        x = put(local, X, "x.jpg", batch="20190501T100000Z-xxxx")
        put(other, A, "a.jpg", batch="20190501T100000Z-aaaa")
        put(other, A, "b.jpg", batch="20190601T100000Z-bbbb")
        put(other, X, "y.jpg")
        local.replace_bucket(other, A)
        assert keys(local, A) == ["data/p/a.jpg", "data/p/b.jpg"]
        assert keys(local, X) == ["data/p/x.jpg"]  # y.jpg of the other catalog is not taken
        assert local.has_alias(x, "q", "x.jpg") and local.media_for(x) is not None
        for obj in local.all_objects():
            assert local.has_alias(obj.id, "q", obj.rel_path)
            assert local.media_for(obj.id) is not None
            assert len(local.thumbs_for(obj.id)) == 1
        assert local.batch_ids() == {
            "20190501T100000Z-aaaa",
            "20190501T100000Z-xxxx",
            "20190601T100000Z-bbbb",
        }
        rows = local.query("SELECT rowid FROM search")
        assert len(rows) == 3  # the search index follows


def test_replace_bucket_keeps_free_ids_and_moves_taken_ones() -> None:
    with catalog.open_in_memory() as local, catalog.open_in_memory() as other:
        put(local, A, "a.jpg")  # id 1
        x = put(local, X, "x.jpg")  # id 2
        put(other, A, "a.jpg")  # id 1: free once the local a.jpg is replaced
        put(other, A, "b.jpg")  # id 2: taken by x.jpg here
        local.replace_bucket(other, A)
        found = {o.key: o.id for o in local.all_objects()}
        assert found["data/p/a.jpg"] == 1
        assert found["data/p/x.jpg"] == x
        assert found["data/p/b.jpg"] not in (1, x)


def test_replace_bucket_drops_unused_batches_only() -> None:
    with catalog.open_in_memory() as local, catalog.open_in_memory() as other:
        put(local, A, "a.jpg", batch="20190501T100000Z-aaaa")
        local.replace_bucket(other, A)  # nothing of A in the other catalog
        assert local.object_count() == 0
        assert local.batch_ids() == set()


def test_replace_bucket_needs_a_writable_catalog() -> None:
    with (
        catalog.open_read_only() as local,
        catalog.open_in_memory() as other,
        pytest.raises(catalog.CatalogError, match="read-only"),
    ):
        local.replace_bucket(other, A)


def test_replace_bucket_rolls_back_on_error(monkeypatch: pytest.MonkeyPatch) -> None:
    with catalog.open_in_memory() as local, catalog.open_in_memory() as other:
        put(local, A, "a.jpg")
        put(other, A, "b.jpg")
        before = local.image()

        def broken(*_: object) -> None:
            raise catalog.CatalogError("broken")

        monkeypatch.setattr(catalog.Catalog, "_insert_bucket", broken)
        with pytest.raises(catalog.CatalogError, match="broken"):
            local.replace_bucket(other, A)
        assert keys(local) == ["data/p/a.jpg"]
        assert local.image() == before
