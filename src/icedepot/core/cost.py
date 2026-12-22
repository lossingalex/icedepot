# SPDX-License-Identifier: Apache-2.0
"""What an archive plan or a restore costs in AWS requests and storage (SPEC 4.1, 4.4, 5.1, 11).

The rates come from ``prices.json``, bundled with the app: the rates of a few regions, with the
date they were checked. A region without rates gets no estimate rather than another region's.
An estimate reads no other file, writes nothing and makes no network call. Amounts are exact
decimals; they are rounded up only for display, so a shown figure is never
lower than the computed one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from importlib.resources import files
from typing import Any

from icedepot.core import media
from icedepot.core.plan import Action, ArchivePlan
from icedepot.core.storage import PART_SIZE, needs_parts, part_size_for

PRICES_FILE = "prices.json"
# Decimal units, as the app shows sizes. AWS bills a GB as 2^30 bytes, so this errs high.
BYTES_PER_GB = Decimal(10**9)
# AWS states the per-object overhead in KB of 1,024 bytes.
BYTES_PER_KB = Decimal(1024)
DAYS_PER_MONTH = Decimal(30)
CENT = Decimal("0.01")

_TEXT_KEYS = ("checked", "source", "currency")
_COMMON_RATE_KEYS = (
    "overhead_standard_kb",
    "overhead_deep_archive_kb",
    "minimum_days",
    "free_internet_gb_month",
    "bulk_hours",
    "standard_hours",
)
_REGION_RATE_KEYS = (
    "deep_archive_storage_gb_month",
    "standard_storage_gb_month",
    "deep_archive_put_per_1000",
    "deep_archive_part_per_1000",
    "deep_archive_other_per_1000",
    "standard_put_per_1000",
    "bulk_retrieval_gb",
    "bulk_requests_per_1000",
    "standard_retrieval_gb",
    "standard_requests_per_1000",
    "internet_out_gb",
)
# Restore tiers, as S3 names them in a RestoreObject request (SPEC 4.4). Bulk is the default.
BULK = "Bulk"
STANDARD_TIER = "Standard"
TIERS = (BULK, STANDARD_TIER)
# Hours within which a restore finishes; also in the price file as bulk_hours and standard_hours.
TIER_HOURS = {BULK: 48, STANDARD_TIER: 12}
DEFAULT_DAYS = 7
MIN_DAYS = 1
MAX_DAYS = 30
# Thumbnails per kind of file: (S3 Standard uploads, bytes). Above what they usually weigh
# (about 20 KB for s256 and 30 KB for a poster, SPEC 7), so the estimate errs high.
THUMBNAILS = {media.PHOTO: (1, 50 * 1024), media.VIDEO: (2, 200 * 1024)}
# Previews, when the archive makes them, by size: a photo preview (usually about 30 KB at
# 512 px, 90 KB at 1024 px) and a 480p clip (usually about 1 MB for 5 seconds, 2 MB for 10),
# counted high in the same way. Each is one S3 Standard upload.
PHOTO_PREVIEW_BYTES = {512: 100 * 1024, 1024: 250 * 1024}
PDFS = "pdf"
CLIP_BYTES = {5: 1536 * 1024, 10: 3 * 1024 * 1024}


def _pictures(counted: set[str]) -> str:
    """What the photo previews of a plan are of: photos, PDFs, or both."""
    if PDFS not in counted:
        return "photos"
    return "photos and PDFs" if media.PHOTO in counted else "PDFs"


class PriceError(Exception):
    """The price data cannot be used."""


@dataclass(frozen=True)
class Prices:
    """The rates of one region, with the details shared by every region."""

    region: str
    region_name: str
    checked: str
    source: str
    currency: str
    deep_archive_storage_gb_month: Decimal
    standard_storage_gb_month: Decimal
    deep_archive_put_per_1000: Decimal
    deep_archive_part_per_1000: Decimal
    deep_archive_other_per_1000: Decimal
    standard_put_per_1000: Decimal
    overhead_standard_kb: Decimal
    overhead_deep_archive_kb: Decimal
    minimum_days: Decimal
    free_internet_gb_month: Decimal
    bulk_hours: Decimal
    standard_hours: Decimal
    bulk_retrieval_gb: Decimal
    bulk_requests_per_1000: Decimal
    standard_retrieval_gb: Decimal
    standard_requests_per_1000: Decimal
    internet_out_gb: Decimal


def _text(raw: dict[str, Any], key: str, where: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        raise PriceError(f"{PRICES_FILE} has no text value for {where}{key!r}.")
    return value


def _rate(raw: dict[str, Any], key: str, where: str) -> Decimal:
    value = raw.get(key)
    if not isinstance(value, str):
        raise PriceError(f"{PRICES_FILE} has no decimal text value for {where}{key!r}.")
    try:
        rate = Decimal(value)
    except InvalidOperation:
        raise PriceError(f"{PRICES_FILE}: {where}{key!r} is not a decimal number.") from None
    if not rate.is_finite() or rate < 0:
        raise PriceError(f"{PRICES_FILE}: {where}{key!r} must be zero or more.")
    return rate


def parse_prices(raw: Any) -> dict[str, Prices]:
    """The rates of each region in the decoded data file, by region code.

    Raises PriceError naming a missing or bad entry.
    """
    if not isinstance(raw, dict):
        raise PriceError(f"{PRICES_FILE} must hold one JSON object.")
    common: dict[str, Any] = {key: _text(raw, key, "") for key in _TEXT_KEYS}
    common.update({key: _rate(raw, key, "") for key in _COMMON_RATE_KEYS})
    regions = raw.get("regions")
    if not isinstance(regions, dict) or not regions:
        raise PriceError(f"{PRICES_FILE} has no 'regions' with their rates.")
    table: dict[str, Prices] = {}
    for region, rates in regions.items():
        where = f"{region}: "
        if not isinstance(rates, dict):
            raise PriceError(f"{PRICES_FILE}: {region!r} must hold its rates.")
        values: dict[str, Any] = {key: _rate(rates, key, where) for key in _REGION_RATE_KEYS}
        table[region] = Prices(
            region=region, region_name=_text(rates, "name", where), **common, **values
        )
    return table


def load_prices() -> dict[str, Prices]:
    """The rates bundled with the app, by region code."""
    try:
        text = (files("icedepot.core") / PRICES_FILE).read_text(encoding="utf-8")
        raw = json.loads(text)
    except (OSError, ValueError) as error:
        raise PriceError(f"{PRICES_FILE} cannot be read: {error}.") from None
    return parse_prices(raw)


def free_download_bytes() -> int:
    """The free internet transfer per month (shared by all regions), in bytes."""
    first = next(iter(load_prices().values()))
    return int(first.free_internet_gb_month * BYTES_PER_GB)


def prices_for(region: str) -> Prices | None:
    """The bundled rates of a region, or None when IceDepot has none for it."""
    return load_prices().get(region)


@dataclass(frozen=True)
class Estimate:
    """The cost of uploading a plan's files once, and of storing them. Unrounded."""

    prices: Prices
    files: int
    bytes: int
    put_requests: int
    part_requests: int
    check_requests: int
    upload: Decimal
    per_month: Decimal
    minimum: Decimal
    thumbnails: int = 0
    thumbnail_bytes: int = 0
    previews: int = 0
    preview_bytes: int = 0
    # The previews counted, in words, such as "512 px photos, 5-second video clips".
    preview_kinds: str = ""

    @property
    def upload_requests(self) -> int:
        return self.put_requests + self.part_requests


def requests_for(size: int, part_size: int = PART_SIZE) -> tuple[int, int]:
    """(PUT-rate requests, part-rate requests) to upload one file, as ``storage.upload`` does.

    A file that fits in one part is one PUT. A larger one is a multipart upload: one start and one
    request per part at the part rate, and one finish at the PUT rate.
    """
    if not needs_parts(size, part_size):
        return 1, 0
    part = part_size_for(size, part_size)
    parts = -(-size // part)  # ceiling division
    return 1, 1 + parts


def checks_for(size: int, part_size: int = PART_SIZE) -> int:
    """HeadObject requests for one file: one after the upload, and one before a multipart upload.

    The archive looks at the key before a multipart upload, so a large file is not sent only to
    be refused at the end.
    """
    return 2 if needs_parts(size, part_size) else 1


def archive_storage_per_month(prices: Prices, files: int, size: int) -> Decimal:
    """A month of Deep Archive storage for ``files`` of ``size`` bytes in total, with the
    overhead S3 adds to each object."""
    overhead_per_object = (
        prices.overhead_standard_kb * BYTES_PER_KB / BYTES_PER_GB * prices.standard_storage_gb_month
        + prices.overhead_deep_archive_kb
        * BYTES_PER_KB
        / BYTES_PER_GB
        * prices.deep_archive_storage_gb_month
    )
    return (
        Decimal(size) / BYTES_PER_GB * prices.deep_archive_storage_gb_month
        + files * overhead_per_object
    )


def storage_per_month(prices: Prices, files: int, size: int, preview_bytes: int) -> Decimal:
    """A month of storage: the files in Deep Archive, and ``preview_bytes`` of thumbnails and
    previews in S3 Standard."""
    previews = Decimal(preview_bytes) / BYTES_PER_GB * prices.standard_storage_gb_month
    return archive_storage_per_month(prices, files, size) + previews


def estimate(
    archive_plan: ArchivePlan,
    prices: Prices,
    part_size: int = PART_SIZE,
    previews: media.Previews = media.ALL_PREVIEWS,
) -> Estimate:
    """Estimate what uploading and storing the plan's files to upload costs.

    Thumbnails and previews are counted by each file's extension, as the archive decides which
    files get them, and by the archive's preview choices. They sit in S3 Standard, which has
    no minimum days, so the 180-day minimum is the Deep Archive part only.
    """
    uploads = archive_plan.with_action(Action.UPLOAD)
    sizes = [entry.file.size for entry in uploads]
    thumbnails = 0
    thumbnail_bytes = 0
    for entry in uploads:
        # A PDF's first page gets the same thumbnail and preview as a photo.
        kind = media.PHOTO if media.is_pdf(entry.rel_path) else media.kind_of(entry.rel_path)
        count, size = THUMBNAILS.get(kind, (0, 0))
        thumbnails += count
        thumbnail_bytes += size
    preview_count = 0
    preview_bytes = 0
    counted: set[str] = set()
    for entry in uploads:
        kind = media.kind_of(entry.rel_path)
        pdf = media.is_pdf(entry.rel_path)
        if (kind == media.PHOTO or pdf) and previews.photos:
            preview_count += 1
            preview_bytes += PHOTO_PREVIEW_BYTES[previews.photo_size]
            counted.add(PDFS if pdf else media.PHOTO)
        elif kind == media.VIDEO and previews.clips:
            preview_count += 1
            preview_bytes += CLIP_BYTES[previews.clip_seconds]
            counted.add(media.VIDEO)
    put_requests = 0
    part_requests = 0
    check_requests = 0
    for size in sizes:
        put, parts = requests_for(size, part_size)
        put_requests += put
        part_requests += parts
        check_requests += checks_for(size, part_size)
    thousand = Decimal(1000)
    upload = (
        put_requests * prices.deep_archive_put_per_1000
        + part_requests * prices.deep_archive_part_per_1000
        + check_requests * prices.deep_archive_other_per_1000
        + (thumbnails + preview_count) * prices.standard_put_per_1000
    ) / thousand
    total_bytes = sum(sizes)
    archive_per_month = archive_storage_per_month(prices, len(sizes), total_bytes)
    per_month = storage_per_month(prices, len(sizes), total_bytes, thumbnail_bytes + preview_bytes)
    minimum = archive_per_month * prices.minimum_days / DAYS_PER_MONTH
    return Estimate(
        prices=prices,
        files=len(sizes),
        bytes=total_bytes,
        put_requests=put_requests,
        part_requests=part_requests,
        check_requests=check_requests,
        upload=upload,
        per_month=per_month,
        minimum=minimum,
        thumbnails=thumbnails,
        thumbnail_bytes=thumbnail_bytes,
        previews=preview_count,
        preview_bytes=preview_bytes,
        preview_kinds=media.Previews(
            photos=bool(counted & {media.PHOTO, PDFS}),
            clips=media.VIDEO in counted,
            photo_size=previews.photo_size,
            clip_seconds=previews.clip_seconds,
        ).describe(_pictures(counted)),
    )


class RestoreEstimateError(ValueError):
    """The tier or the number of days of a restore is not allowed."""


def check_tier(tier: str) -> str:
    """The tier as S3 spells it, for any case of Bulk or Standard. Raises RestoreEstimateError."""
    for name in TIERS:
        if tier.strip().lower() == name.lower():
            return name
    raise RestoreEstimateError(f"The tier must be Bulk or Standard, not {tier!r}.")


def check_days(days: int) -> int:
    """The number of days the restored copy is kept, 1 to 30. Raises RestoreEstimateError."""
    if not MIN_DAYS <= days <= MAX_DAYS:
        raise RestoreEstimateError(
            f"The restored copy can be kept {MIN_DAYS} to {MAX_DAYS} days, not {days}."
        )
    return days


@dataclass(frozen=True)
class RestoreEstimate:
    """What restoring and downloading some files costs, and when they should be ready. Unrounded.

    ``free_gb`` is the free internet transfer this month that the estimate assumed was left.
    """

    prices: Prices
    tier: str
    days: int
    files: int
    bytes: int
    retrieval: Decimal
    requests: Decimal
    copy: Decimal
    downloads: Decimal
    transfer: Decimal
    free_gb: Decimal
    hours: int

    @property
    def total(self) -> Decimal:
        return self.retrieval + self.requests + self.copy + self.downloads + self.transfer

    @property
    def charged_gb(self) -> Decimal:
        """GB of the download charged at the internet rate, beyond the free GB left."""
        return max(Decimal(0), Decimal(self.bytes) / BYTES_PER_GB - self.free_gb)


def restore_estimate(
    files: int,
    total_bytes: int,
    prices: Prices,
    tier: str = BULK,
    days: int = DEFAULT_DAYS,
    free_gb: Decimal | None = None,
) -> RestoreEstimate:
    """Estimate a restore of ``files`` files of ``total_bytes`` in all (SPEC 11).

    Retrieval per GB and per request at the tier's rates, the temporary copy at the S3
    Standard rate for ``days`` (a month is 30 days), one GET per file to download it, and the
    internet transfer above the free GB left this month (all of the allowance when not given:
    IceDepot cannot see other downloads from the account). Raises RestoreEstimateError.
    """
    tier = check_tier(tier)
    days = check_days(days)
    if files < 0 or total_bytes < 0:
        raise RestoreEstimateError("The number of files and their size cannot be negative.")
    free = prices.free_internet_gb_month if free_gb is None else max(Decimal(0), free_gb)
    gigabytes = Decimal(total_bytes) / BYTES_PER_GB
    thousand = Decimal(1000)
    if tier == BULK:
        per_gb, per_1000, hours = (
            prices.bulk_retrieval_gb,
            prices.bulk_requests_per_1000,
            prices.bulk_hours,
        )
    else:
        per_gb, per_1000, hours = (
            prices.standard_retrieval_gb,
            prices.standard_requests_per_1000,
            prices.standard_hours,
        )
    return RestoreEstimate(
        prices=prices,
        tier=tier,
        days=days,
        files=files,
        bytes=total_bytes,
        retrieval=gigabytes * per_gb,
        requests=files * per_1000 / thousand,
        copy=gigabytes * prices.standard_storage_gb_month * days / DAYS_PER_MONTH,
        downloads=files * prices.deep_archive_other_per_1000 / thousand,
        transfer=max(Decimal(0), gigabytes - free) * prices.internet_out_gb,
        free_gb=free,
        hours=int(hours),
    )


def format_money(amount: Decimal) -> str:
    """US dollars rounded up to the cent; "under $0.01" above zero and below a cent."""
    if amount <= 0:
        return "$0.00"
    if amount < CENT:
        return "under $0.01"
    rounded = amount.quantize(CENT, rounding=ROUND_CEILING)
    return f"${rounded:,.2f}"
