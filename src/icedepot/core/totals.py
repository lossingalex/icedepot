# SPDX-License-Identifier: Apache-2.0
"""What the archive holds in total: files, size, monthly cost and files per year (specs/home-page).

Read from the local catalog only, so it answers without AWS. Only verified files count.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from icedepot.core import browse, cost
from icedepot.core.catalog import STATUS_VERIFIED, Catalog, bucket_region


@dataclass(frozen=True)
class Year:
    """The verified files of one year, by their capture date or else their modified time."""

    year: int
    files: int


@dataclass(frozen=True)
class Totals:
    files: int = 0
    bytes: int = 0
    collections: int = 0
    preview_bytes: int = 0
    since: str | None = None  # when the first of the files was uploaded
    years: tuple[Year, ...] = ()  # oldest first
    per_month: Decimal | None = None  # None when the region's prices are not known


def archive_totals(cat: Catalog, bucket: str | None) -> Totals:
    """The totals of ``bucket``. All zero when it holds no verified file."""
    if bucket is None:
        return Totals()
    where = "FROM objects o WHERE o.bucket = ? AND o.status = ?"
    params = (bucket, STATUS_VERIFIED)
    files, size, names, since = cat.query(
        "SELECT count(*), coalesce(sum(o.size), 0), count(DISTINCT o.place_collection), "
        f"min(o.uploaded_at) {where}",
        params,
    )[0]
    if not files:
        return Totals()
    # Files with the same content share their thumbnails and previews: each is stored once.
    previews = cat.query(  # `where` is a fixed text; values are parameters
        "SELECT coalesce(sum(bytes), 0) FROM (SELECT t.key, max(t.bytes) AS bytes "  # noqa: S608
        f"FROM thumbs t WHERE t.object_id IN (SELECT o.id {where}) GROUP BY t.key)",
        params,
    )[0][0]
    counted: dict[int, int] = {}
    for month in browse.timeline(cat, bucket):
        counted[month.year] = counted.get(month.year, 0) + month.files
    prices = cost.prices_for(bucket_region(bucket) or "")
    return Totals(
        files=int(files),
        bytes=int(size),
        collections=int(names),
        preview_bytes=int(previews),
        since=since,
        years=tuple(Year(year, counted[year]) for year in sorted(counted)),
        per_month=cost.storage_per_month(prices, int(files), int(size), int(previews))
        if prices is not None
        else None,
    )


def recently_archived(cat: Catalog, bucket: str | None, limit: int = 8) -> list[browse.Item]:
    """The verified files of ``bucket`` uploaded last, the newest first."""
    rows = cat.query(
        "SELECT o.id FROM objects o WHERE o.bucket = ? AND o.status = ? "
        "ORDER BY o.uploaded_at DESC, o.id DESC LIMIT ?",
        (bucket, STATUS_VERIFIED, limit),
    )
    return browse.items(cat, [int(row[0]) for row in rows])
