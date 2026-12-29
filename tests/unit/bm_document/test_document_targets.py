# SPDX-License-Identifier: Apache-2.0
"""A goal's Target line, changed in the Business Model document: the direction, the sign and a
multiple are read as written. "no less than ₹5 L" was read as at most, "−₹5 L" as +₹5 L and
"2.5×" as 2.5%."""

from __future__ import annotations

from decimal import Decimal

import pytest

from othor.bm_document.build import target_text
from othor.bm_document.fields import parse_target


@pytest.mark.parametrize(
    ("words", "direction"),
    [
        ("at least ₹5 L", "at_least"),
        ("no less than ₹5 L", "at_least"),
        ("not less than ₹5 L", "at_least"),
        ("not below ₹5 L", "at_least"),
        ("over ₹5 L", "at_least"),
        ("at most ₹5 L", "at_most"),
        ("no more than ₹5 L", "at_most"),
        ("not more than ₹5 L", "at_most"),
        ("not over ₹5 L", "at_most"),
        ("under ₹5 L", "at_most"),
    ],
)
def test_the_direction_is_read_as_written(words: str, direction: str) -> None:
    other = "at_most" if direction == "at_least" else "at_least"
    got = parse_target(words, "inr", {"direction": other})
    assert got == {"target": "500000", "direction": direction}


@pytest.mark.parametrize(
    ("unit", "target"),
    [
        ("inr", "-500000"),
        ("inr", "500000"),
        ("percent", "-0.05"),
        ("days", "-3"),
        ("ratio", "2.5"),
        ("ratio", "0.4"),
    ],
)
def test_a_target_reads_back_as_the_document_writes_it(unit: str, target: str) -> None:
    written = target_text({"target": target, "direction": "at_most"}, unit)
    got = parse_target(written, unit, {})
    assert (Decimal(got["target"]), got["direction"]) == (Decimal(target), "at_most"), written


def test_a_dash_between_words_is_not_a_minus() -> None:
    assert parse_target("at least - ₹5 L", "inr", {})["target"] == "500000"
    assert parse_target("at least 2.5x", "ratio", {})["target"] == "2.5"
