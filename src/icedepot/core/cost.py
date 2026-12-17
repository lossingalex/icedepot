# SPDX-License-Identifier: Apache-2.0
"""What an archive plan costs in AWS requests and storage (SPEC 4.1, 5.1 step 4 and 11).

The rates come from ``prices.json``, bundled with the app, with the region they are for and the
date they were checked. An estimate reads no other file, writes nothing and makes no network call.
Amounts are exact decimals; they are rounded up only for display, so a shown figure is never
lower than the computed one.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from importlib.resources import files
from typing import Any

from icedepot.core.plan import Action, ArchivePlan
from icedepot.core.storage import PART_SIZE, part_size_for

PRICES_FILE = "prices.json"
# Decimal units, as the app shows sizes. AWS bills a GB as 2^30 bytes, so this errs high.
BYTES_PER_GB = Decimal(10**9)
# AWS states the per-object overhead in KB of 1,024 bytes.
BYTES_PER_KB = Decimal(1024)
DAYS_PER_MONTH = Decimal(30)
CENT = Decimal("0.01")

_TEXT_KEYS = ("region", "region_name", "checked", "source", "currency")
_RATE_KEYS = (
    "deep_archive_storage_gb_month",
    "standard_storage_gb_month",
    "deep_archive_put_per_1000",
    "deep_archive_part_per_1000",
    "deep_archive_other_per_1000",
    "overhead_standard_kb",
    "overhead_deep_archive_kb",
    "minimum_days",
)


class PriceError(Exception):
    """The price data cannot be used."""


@dataclass(frozen=True)
class Prices:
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
    overhead_standard_kb: Decimal
    overhead_deep_archive_kb: Decimal
    minimum_days: Decimal


def parse_prices(raw: Any) -> Prices:
    """Prices from the decoded data file. Raises PriceError naming a missing or bad entry."""
    if not isinstance(raw, dict):
        raise PriceError(f"{PRICES_FILE} must hold one JSON object.")
    values: dict[str, Any] = {}
    for key in _TEXT_KEYS:
        value = raw.get(key)
        if not isinstance(value, str) or not value:
            raise PriceError(f"{PRICES_FILE} has no text value for {key!r}.")
        values[key] = value
    for key in _RATE_KEYS:
        value = raw.get(key)
        if not isinstance(value, str):
            raise PriceError(f"{PRICES_FILE} has no decimal text value for {key!r}.")
        try:
            rate = Decimal(value)
        except InvalidOperation:
            raise PriceError(f"{PRICES_FILE}: {key!r} is not a decimal number.") from None
        if not rate.is_finite() or rate < 0:
            raise PriceError(f"{PRICES_FILE}: {key!r} must be zero or more.")
        values[key] = rate
    return Prices(**values)


def load_prices() -> Prices:
    """The rates bundled with the app."""
    try:
        text = (files("icedepot.core") / PRICES_FILE).read_text(encoding="utf-8")
        raw = json.loads(text)
    except (OSError, ValueError) as error:
        raise PriceError(f"{PRICES_FILE} cannot be read: {error}.") from None
    return parse_prices(raw)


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

    @property
    def upload_requests(self) -> int:
        return self.put_requests + self.part_requests


def requests_for(size: int, part_size: int = PART_SIZE) -> tuple[int, int]:
    """(PUT-rate requests, part-rate requests) to upload one file, as ``storage.upload`` does.

    A file that fits in one part is one PUT. A larger one is a multipart upload: one start and one
    request per part at the part rate, and one finish at the PUT rate.
    """
    part = part_size_for(size, part_size)
    if size <= part:
        return 1, 0
    parts = -(-size // part)  # ceiling division
    return 1, 1 + parts


def estimate(archive_plan: ArchivePlan, prices: Prices, part_size: int = PART_SIZE) -> Estimate:
    """Estimate what uploading and storing the plan's files to upload costs."""
    sizes = [entry.file.size for entry in archive_plan.with_action(Action.UPLOAD)]
    put_requests = 0
    part_requests = 0
    for size in sizes:
        put, parts = requests_for(size, part_size)
        put_requests += put
        part_requests += parts
    check_requests = len(sizes)
    thousand = Decimal(1000)
    upload = (
        put_requests * prices.deep_archive_put_per_1000
        + part_requests * prices.deep_archive_part_per_1000
        + check_requests * prices.deep_archive_other_per_1000
    ) / thousand
    total_bytes = sum(sizes)
    overhead_per_object = (
        prices.overhead_standard_kb * BYTES_PER_KB / BYTES_PER_GB * prices.standard_storage_gb_month
        + prices.overhead_deep_archive_kb
        * BYTES_PER_KB
        / BYTES_PER_GB
        * prices.deep_archive_storage_gb_month
    )
    per_month = (
        Decimal(total_bytes) / BYTES_PER_GB * prices.deep_archive_storage_gb_month
        + len(sizes) * overhead_per_object
    )
    minimum = per_month * prices.minimum_days / DAYS_PER_MONTH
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
    )


def format_money(amount: Decimal) -> str:
    """US dollars rounded up to the cent; "under $0.01" above zero and below a cent."""
    if amount <= 0:
        return "$0.00"
    if amount < CENT:
        return "under $0.01"
    rounded = amount.quantize(CENT, rounding=ROUND_CEILING)
    return f"${rounded:,.2f}"


def other_region(prices: Prices, bucket_region: str | None) -> bool:
    """True when the bucket's region is known and is not the region of the prices."""
    return bucket_region is not None and bucket_region != prices.region
