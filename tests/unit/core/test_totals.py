# SPDX-License-Identifier: Apache-2.0
"""What the archive holds in total: specs/home-page. Made-up files, no AWS."""

from __future__ import annotations

from decimal import Decimal

import pytest

from icedepot.core import catalog, cost, media, totals
from tests.browse_fixtures import BUCKET, OTHER_BUCKET, add


@pytest.fixture
def cat() -> catalog.Catalog:
    found = catalog.open_in_memory()
    found.start_batch("b1", "/pictures", "photos-2019", bucket=BUCKET)
    return found


def test_an_empty_archive_has_no_totals(cat: catalog.Catalog) -> None:
    assert totals.archive_totals(cat, BUCKET) == totals.Totals()
    assert totals.archive_totals(cat, None) == totals.Totals()
    assert totals.recently_archived(cat, BUCKET) == []


def test_totals_count_verified_files_of_the_bucket(cat: catalog.Catalog) -> None:
    add(cat, "a.jpg", captured_at="2019-07-02T10:00:00", variants=(media.GRID,))
    add(cat, "b.jpg", captured_at="2019-12-31T23:59:59")
    add(cat, "c.txt", collection="papers", size=500, mtime="2021-06-01T12:00:00")
    add(cat, "gone.jpg", status=catalog.STATUS_MISSING)
    add(cat, "half.jpg", status=catalog.STATUS_UPLOADING)
    add(cat, "elsewhere.jpg", bucket=OTHER_BUCKET, size=7)
    found = totals.archive_totals(cat, BUCKET)
    assert (found.files, found.bytes, found.collections) == (3, 2500, 2)
    assert found.preview_bytes == 10
    assert found.years == (totals.Year(2019, 2), totals.Year(2021, 1))
    assert found.per_month is None  # no bundled prices for eu-west-3
    prices = cost.prices_for("us-east-1")
    assert prices is not None
    elsewhere = totals.archive_totals(cat, OTHER_BUCKET)
    assert elsewhere.per_month == cost.storage_per_month(prices, 1, 7, 0)


def test_shared_previews_are_counted_once(cat: catalog.Catalog) -> None:
    add(cat, "a.jpg")
    add(cat, "copy.jpg")
    for one in cat.all_objects():
        cat.add_thumb(one.id, media.GRID, "_thumbs/ab/abc/s256.webp", 300)
    assert totals.archive_totals(cat, BUCKET).preview_bytes == 300


def test_recently_archived_is_newest_first(cat: catalog.Catalog) -> None:
    for name in ("one.jpg", "two.jpg", "three.jpg"):
        add(cat, name)
    add(cat, "missing.jpg", status=catalog.STATUS_MISSING)
    names = [item.name for item in totals.recently_archived(cat, BUCKET, 2)]
    assert names == ["three.jpg", "two.jpg"]


def test_storage_per_month_matches_the_deep_archive_price() -> None:
    prices = cost.prices_for("us-east-1")
    assert prices is not None
    terabyte = cost.storage_per_month(prices, 1, 10**12, 0)
    assert Decimal("0.99") <= terabyte < Decimal("1.00")
    with_previews = cost.storage_per_month(prices, 1, 10**12, 10**9)
    assert with_previews - terabyte == prices.standard_storage_gb_month
