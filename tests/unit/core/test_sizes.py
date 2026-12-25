# SPDX-License-Identifier: Apache-2.0
"""Sizes as people write them. No files, no AWS call."""

from __future__ import annotations

import pytest

from icedepot.core import sizes


@pytest.mark.parametrize(
    ("text", "size"),
    [
        ("0", 0),
        ("2000", 2000),
        ("7 bytes", 7),
        ("500KB", 500_000),
        (" 1.5 gb ", 1_500_000_000),
        ("10m", 10_000_000),
        ("1000000TB", 10**18),
    ],
)
def test_parse(text: str, size: int) -> None:
    assert sizes.parse(text) == size


@pytest.mark.parametrize("text", ["", "big", "-1", "1,5 GB", "1 PB", "1000001TB", "9" * 400, "٣"])
def test_not_a_size(text: str) -> None:
    with pytest.raises(sizes.SizeError):
        sizes.parse(text)


@pytest.mark.parametrize(
    ("size", "text"),
    [
        (1, "1 byte"),
        (999, "999 bytes"),
        (10_000, "10 KB"),
        (1_500_000, "1.5 MB"),
        (4_000_000_001, "4.000000001 GB"),
        (10**18, "1000000 TB"),
    ],
)
def test_exact_is_read_back(size: int, text: str) -> None:
    assert sizes.exact(size) == text
    assert sizes.parse(text) == size
