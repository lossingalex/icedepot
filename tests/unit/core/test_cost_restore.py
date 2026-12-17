# SPDX-License-Identifier: Apache-2.0
"""The restore estimate: specs/cost-estimate. Price data only, no AWS call."""

from __future__ import annotations

import json
from decimal import Decimal
from importlib.resources import files

import pytest

from icedepot.core import cost

GB = int(cost.BYTES_PER_GB)


@pytest.fixture
def prices() -> cost.Prices:
    found = cost.prices_for("us-east-1")
    assert found is not None
    return found


def test_every_region_has_restore_rates() -> None:
    raw = json.loads((files("icedepot.core") / cost.PRICES_FILE).read_text(encoding="utf-8"))
    for region in raw["regions"]:
        found = cost.prices_for(region)
        assert found is not None
        assert found.bulk_retrieval_gb < found.standard_retrieval_gb
        assert found.bulk_requests_per_1000 < found.standard_requests_per_1000
        assert found.internet_out_gb > 0


def test_tier_hours_match_the_price_file(prices: cost.Prices) -> None:
    assert cost.TIER_HOURS == {
        cost.BULK: int(prices.bulk_hours),
        cost.STANDARD_TIER: int(prices.standard_hours),
    }


def test_tier_names_are_read_in_any_case() -> None:
    assert cost.check_tier("bulk") == "Bulk"
    assert cost.check_tier(" STANDARD ") == "Standard"
    with pytest.raises(cost.RestoreEstimateError, match="Bulk or Standard"):
        cost.check_tier("Expedited")


@pytest.mark.parametrize("days", [0, 31, -1])
def test_days_out_of_range_are_refused(days: int) -> None:
    with pytest.raises(cost.RestoreEstimateError, match="1 to 30 days"):
        cost.check_days(days)


def test_five_gb_folder_with_bulk(prices: cost.Prices) -> None:
    found = cost.restore_estimate(1000, 5 * GB, prices)
    assert found.tier == "Bulk"
    assert found.days == 7
    assert found.hours == 48
    assert found.retrieval == Decimal("0.0125")
    assert found.requests == Decimal("0.025")
    assert found.copy == 5 * prices.standard_storage_gb_month * 7 / 30
    assert found.downloads == 1000 * prices.deep_archive_other_per_1000 / 1000
    assert found.transfer == 0
    assert found.charged_gb == 0
    assert found.total == (
        found.retrieval + found.requests + found.copy + found.downloads + found.transfer
    )
    assert cost.format_money(found.total).startswith("$0.0")


def test_standard_is_faster_and_dearer(prices: cost.Prices) -> None:
    bulk = cost.restore_estimate(10, GB, prices, cost.BULK)
    standard = cost.restore_estimate(10, GB, prices, "standard")
    assert standard.hours == 12
    assert standard.retrieval == prices.standard_retrieval_gb
    assert standard.total > bulk.total


def test_above_the_free_allowance(prices: cost.Prices) -> None:
    found = cost.restore_estimate(1, 150 * GB, prices)
    assert found.charged_gb == 50
    assert found.transfer == 50 * prices.internet_out_gb
    used = cost.restore_estimate(1, 150 * GB, prices, free_gb=Decimal(0))
    assert used.transfer == 150 * prices.internet_out_gb
    assert cost.restore_estimate(1, GB, prices, free_gb=Decimal(-5)).free_gb == 0


def test_bad_values_are_refused(prices: cost.Prices) -> None:
    with pytest.raises(cost.RestoreEstimateError):
        cost.restore_estimate(-1, 0, prices)
    with pytest.raises(cost.RestoreEstimateError):
        cost.restore_estimate(1, 1, prices, days=40)
