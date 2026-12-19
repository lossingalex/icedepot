# SPDX-License-Identifier: Apache-2.0
"""The cost estimate: specs/cost-estimate. No file is read but the price data, no AWS call."""

import json
import socket
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

import pytest

from icedepot.core import cost, media, plan, scanner
from icedepot.core.cost import PriceError
from icedepot.core.plan import Action
from icedepot.core.storage import MIB

MB = 10**6


def bundled() -> dict[str, Any]:
    raw = json.loads((files("icedepot.core") / cost.PRICES_FILE).read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    return raw


def entry(rel_path: str, size: int, action: Action = Action.UPLOAD) -> plan.PlanEntry:
    item = scanner.ScannedFile(rel_path, Path("/nowhere") / rel_path, size, 1)
    return plan.PlanEntry(scanner.HashedFile(item, "0" * 64, size, 1), action, f"data/c/{rel_path}")


def a_plan(*entries: plan.PlanEntry) -> plan.ArchivePlan:
    return plan.ArchivePlan(collection="c", entries=list(entries))


@pytest.fixture
def prices() -> cost.Prices:
    found = cost.prices_for("us-east-1")
    assert found is not None
    return found


def overhead(prices: cost.Prices) -> Decimal:
    gb = Decimal(10**9)
    return (
        8 * Decimal(1024) / gb * prices.standard_storage_gb_month
        + 32 * Decimal(1024) / gb * prices.deep_archive_storage_gb_month
    )


# --- Price data file --------------------------------------------------------


def test_bundled_rates(prices: cost.Prices) -> None:
    assert prices.region == "us-east-1"
    assert prices.region_name == "US East (N. Virginia)"
    assert prices.checked == "2026-12-17"
    assert prices.currency == "USD"
    assert prices.deep_archive_storage_gb_month == Decimal("0.00099")
    assert prices.standard_storage_gb_month == Decimal("0.023")
    assert prices.deep_archive_put_per_1000 == Decimal("0.05")
    assert prices.deep_archive_part_per_1000 == Decimal("0.005")
    assert prices.deep_archive_other_per_1000 == Decimal("0.0004")
    assert prices.overhead_standard_kb == 8
    assert prices.overhead_deep_archive_kb == 32
    assert prices.minimum_days == 180


def test_sydney_rates() -> None:
    sydney = cost.prices_for("ap-southeast-2")
    assert sydney is not None
    assert sydney.region_name == "Asia Pacific (Sydney)"
    assert sydney.checked == "2026-12-17"
    assert sydney.deep_archive_storage_gb_month == Decimal("0.002")
    assert sydney.deep_archive_put_per_1000 == Decimal("0.06")
    assert sydney.deep_archive_part_per_1000 == Decimal("0.0055")


def test_every_region_has_every_rate() -> None:
    table = cost.load_prices()
    assert {"us-east-1", "ap-southeast-1", "ap-southeast-2"} <= set(table)
    for prices in table.values():
        assert prices.region_name
        assert prices.deep_archive_storage_gb_month > 0
        assert prices.deep_archive_put_per_1000 > 0


def test_region_without_prices() -> None:
    assert cost.prices_for("af-south-1") is None


@pytest.mark.parametrize("key", ["checked", "minimum_days", "regions"])
def test_missing_entry_is_named(key: str) -> None:
    raw = bundled()
    del raw[key]
    with pytest.raises(PriceError, match=key):
        cost.parse_prices(raw)


@pytest.mark.parametrize("key", ["name", "deep_archive_put_per_1000"])
def test_missing_region_entry_is_named(key: str) -> None:
    raw = bundled()
    del raw["regions"]["ap-southeast-2"][key]
    with pytest.raises(PriceError, match=f"ap-southeast-2: '{key}'"):
        cost.parse_prices(raw)


@pytest.mark.parametrize("value", ["cheap", "-0.01", "NaN", 0.05])
def test_bad_rate_is_named(value: object) -> None:
    raw = bundled()
    raw["regions"]["us-east-1"]["deep_archive_storage_gb_month"] = value
    with pytest.raises(PriceError, match="deep_archive_storage_gb_month"):
        cost.parse_prices(raw)


def test_region_without_its_rates() -> None:
    raw = bundled()
    raw["regions"]["us-east-1"] = "cheap"
    with pytest.raises(PriceError, match="us-east-1"):
        cost.parse_prices(raw)


def test_unreadable_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cost, "PRICES_FILE", "missing.json")
    with pytest.raises(PriceError, match="cannot be read"):
        cost.load_prices()


def test_not_an_object() -> None:
    with pytest.raises(PriceError):
        cost.parse_prices([])


# --- What is counted --------------------------------------------------------


def test_only_files_to_upload_are_counted(prices: cost.Prices) -> None:
    result = cost.estimate(
        a_plan(
            entry("new.jpg", 10),
            entry("old.jpg", 1_000, Action.ALREADY_ARCHIVED),
            entry("copy.jpg", 1_000, Action.DUPLICATE_OF_ARCHIVE),
            entry("twin.jpg", 1_000, Action.DUPLICATE_IN_BATCH),
            entry("long.jpg", 1_000, Action.KEY_TOO_LONG),
        ),
        prices,
    )
    assert (result.files, result.bytes) == (1, 10)
    assert (result.put_requests, result.part_requests, result.check_requests) == (1, 0, 1)


def test_renamed_files_are_counted(prices: cost.Prices) -> None:
    renamed = plan.PlanEntry(entry("a.jpg", 5).file, Action.UPLOAD, "data/c/a (2).jpg", True)
    assert cost.estimate(a_plan(renamed), prices).files == 1


def test_empty_plan_costs_nothing(prices: cost.Prices) -> None:
    result = cost.estimate(a_plan(), prices)
    assert (result.upload, result.per_month, result.minimum) == (0, 0, 0)


# --- Upload requests --------------------------------------------------------


def test_small_files(prices: cost.Prices) -> None:
    result = cost.estimate(a_plan(*(entry(f"{n}.bin", 5 * MB) for n in range(1000))), prices)
    assert (result.put_requests, result.part_requests, result.check_requests) == (1000, 0, 1000)
    assert result.upload == Decimal("0.05") + Decimal("0.0004")
    assert result.upload_requests == 1000


def test_large_file(prices: cost.Prices) -> None:
    result = cost.estimate(a_plan(entry("film.bin", 200 * MIB)), prices)
    # One start and 4 parts at the part rate, one finish at the PUT rate, a check before and after.
    assert (result.put_requests, result.part_requests, result.check_requests) == (1, 5, 2)
    assert result.upload == (Decimal("0.05") + 5 * Decimal("0.005") + 2 * Decimal("0.0004")) / 1000


def test_file_of_exactly_one_part_is_one_put() -> None:
    assert cost.requests_for(64 * MIB) == (1, 0)
    assert cost.requests_for(64 * MIB + 1) == (1, 3)
    assert cost.requests_for(0) == (1, 0)


def test_follows_the_upload_part_size() -> None:
    assert cost.requests_for(12 * MIB, part_size=5 * MIB) == (1, 4)


def test_very_large_file_keeps_within_ten_thousand_parts() -> None:
    size = 1000 * 1024 * MIB  # 1,000 GiB: 64 MiB parts would need 16,000
    _put, parts = cost.requests_for(size)
    assert parts - 1 <= 10_000


# --- Storage and the 180-day minimum ----------------------------------------


def test_one_gigabyte(prices: cost.Prices) -> None:
    result = cost.estimate(a_plan(entry("big.bin", 10**9)), prices)
    assert result.per_month == Decimal("0.00099") + overhead(prices)


def test_minimum_is_six_months(prices: cost.Prices) -> None:
    result = cost.estimate(a_plan(entry("big.bin", 100 * 10**9)), prices)
    assert result.minimum == result.per_month * 6


# --- Display ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("amount", "shown"),
    [
        ("0", "$0.00"),
        ("0.0004", "under $0.01"),
        ("0.01", "$0.01"),
        ("1.021", "$1.03"),
        ("1.02", "$1.02"),
        ("1234.5", "$1,234.50"),
    ],
)
def test_format_money(amount: str, shown: str) -> None:
    assert cost.format_money(Decimal(amount)) == shown


def test_sydney_costs_more(prices: cost.Prices) -> None:
    sydney = cost.prices_for("ap-southeast-2")
    assert sydney is not None
    one_file = a_plan(entry("a.jpg", 5 * MB))
    assert cost.estimate(one_file, sydney).per_month > cost.estimate(one_file, prices).per_month
    assert cost.estimate(one_file, sydney).upload > cost.estimate(one_file, prices).upload


# --- Changes nothing --------------------------------------------------------


def test_estimate_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        raise AssertionError("network call")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    prices = cost.prices_for("us-east-1")
    assert prices is not None
    result = cost.estimate(a_plan(entry("a.jpg", 5 * MB)), prices)
    assert result.files == 1


# --- Thumbnails ---------------------------------------------------------------


def test_standard_put_rates() -> None:
    table = cost.load_prices()
    assert table["us-east-1"].standard_put_per_1000 == Decimal("0.005")
    assert table["eu-central-1"].standard_put_per_1000 == Decimal("0.0054")
    assert table["ap-southeast-2"].standard_put_per_1000 == Decimal("0.0055")


def test_thumbnails_of_photos_and_a_video(prices: cost.Prices) -> None:
    result = cost.estimate(
        a_plan(entry("a.jpg", 5), entry("B.HEIC", 5), entry("clip.mp4", 5), entry("doc.pdf", 5)),
        prices,
        previews=media.NO_PREVIEWS,
    )
    assert result.thumbnails == 5  # a PDF's first page gets a thumbnail like a photo
    assert result.thumbnail_bytes == 350 * 1024
    uploads = 4 * Decimal("0.05") + 4 * Decimal("0.0004") + 5 * Decimal("0.005")
    assert result.upload == uploads / 1000


def test_thumbnails_are_kept_out_of_the_minimum(prices: cost.Prices) -> None:
    photo = cost.estimate(a_plan(entry("a.jpg", 10**9)), prices)
    other = cost.estimate(a_plan(entry("a.bin", 10**9)), prices)
    extra = Decimal(50 * 1024 + 100 * 1024) / Decimal(10**9) * prices.standard_storage_gb_month
    assert photo.per_month == other.per_month + extra
    assert photo.minimum == other.minimum


# --- Previews -----------------------------------------------------------------


def test_previews_of_photos_and_a_video(prices: cost.Prices) -> None:
    files = a_plan(entry("a.jpg", 5), entry("b.jpg", 5), entry("clip.mp4", 5), entry("d.txt", 5))
    result = cost.estimate(files, prices)
    assert result.previews == 3
    assert result.preview_bytes == 2 * 100 * 1024 + 1536 * 1024  # 512 px and 5 s: 1.7 MB
    assert result.preview_kinds == "512 px photos, 5-second video clips"
    without = cost.estimate(files, prices, previews=media.NO_PREVIEWS)
    assert (without.previews, without.preview_bytes, without.preview_kinds) == (0, 0, "")
    assert result.upload == without.upload + 3 * prices.standard_put_per_1000 / 1000
    assert result.minimum == without.minimum


def test_clips_can_be_left_out(prices: cost.Prices) -> None:
    files = a_plan(entry("a.jpg", 5), entry("clip.mp4", 5))
    photos_only = cost.estimate(files, prices, previews=media.Previews(photos=True, clips=False))
    assert (photos_only.previews, photos_only.preview_bytes) == (1, 100 * 1024)
    assert photos_only.preview_kinds == "512 px photos"
    clips_only = cost.estimate(files, prices, previews=media.Previews(photos=False, clips=True))
    assert (clips_only.previews, clips_only.preview_bytes) == (1, 1536 * 1024)
    assert clips_only.preview_kinds == "5-second video clips"


def test_larger_previews_are_counted_at_their_size(prices: cost.Prices) -> None:
    files = a_plan(entry("a.jpg", 5), entry("b.jpg", 5), entry("clip.mp4", 5))
    larger = media.Previews(photo_size=1024, clip_seconds=10)
    result = cost.estimate(files, prices, previews=larger)
    assert result.previews == 3
    assert result.preview_bytes == 2 * 250 * 1024 + 3 * 1024 * 1024  # 3.5 MB
    assert result.preview_kinds == "1024 px photos, 10-second video clips"
    assert result.per_month > cost.estimate(files, prices).per_month


def test_preview_kinds_name_only_what_the_plan_holds(prices: cost.Prices) -> None:
    photos = cost.estimate(a_plan(entry("a.jpg", 5)), prices)
    assert photos.preview_kinds == "512 px photos"
