# SPDX-License-Identifier: Apache-2.0
"""#350 (figure style 23): a money range is written in the unit its ends need, never in crore
to one decimal for a number in lakh ('₹4.8–5.2 L', never '₹0.0–0.1 Cr'); a range that crosses
zero keeps both ends, the minus before the symbol. A run sealed before keeps its words."""

from __future__ import annotations

import pytest

from othor.briefs import values
from othor.briefs.values import figure_style
from othor.core import fmt


@pytest.mark.parametrize(
    ("lo", "hi", "like", "want"),
    [
        (480_000, 520_000, None, "₹4.8–5.2 L"),
        (480_000, 520_000, 500_000, "₹4.8–5.2 L"),  # a goal's band beside its ₹5 L target
        (4_500_000, 5_500_000, None, "₹45–55 L"),
        (8_100_000, 12_400_000, None, "₹0.81–1.24 Cr"),  # one unit, the larger end's
        (559_000_000, 585_000_000, None, "₹55.9–58.5 Cr"),  # crore as before
        (-24_300_000, 23_800_000, None, "−₹2.43 Cr to ₹2.38 Cr"),
    ],
)
def test_a_money_range_is_in_the_unit_its_ends_need(lo, hi, like, want) -> None:  # type: ignore[no-untyped-def]
    with fmt.money_style("INR"), figure_style("23"):
        assert values.band("inr", lo, hi, like=like) == want


@pytest.mark.parametrize(
    ("cur", "lo", "hi", "like", "want"),
    [
        ("INR", 4_500_000, 5_500_000, 27_500_000, "₹0.45–0.55 Cr"),  # near: the target's unit
        ("INR", 8_000_000, 9_500_000, 95_000_000, "₹0.80–0.95 Cr"),  # ten times: still shared
        ("INR", 8_000_000, 9_500_000, 114_000_000, "₹80–95 L"),  # never '₹0.8–1 Cr'
        ("INR", 480_000, 520_000, 10_400_000, "₹4.8–5.2 L"),  # never '₹0.05 Cr'
        ("INR", 480_000, 520_000, 600_000_000, "₹4.8–5.2 L"),  # never '<₹0.1 Cr to ₹0.1 Cr'
        ("INR", -520_000, -480_000, 600_000_000, "−₹5.2 L to −₹4.8 L"),
        ("INR", 0, 0, 600_000_000, "₹0"),
        ("USD", 480_000, 520_000, 600_000_000, "$480–520K"),  # never '<$1M to $1M'
    ],
)
def test_a_target_far_above_the_range_never_hides_its_figures(cur, lo, hi, like, want) -> None:  # type: ignore[no-untyped-def]
    with fmt.money_style(cur), figure_style("23"):
        assert values.band("inr", lo, hi, like=like) == want


def test_a_dollar_range_too() -> None:
    with fmt.money_style("USD"), figure_style("23"):
        assert values.band("inr", 48_000, 52_000) == "$48–52K"


def test_a_run_sealed_before_keeps_its_words() -> None:
    for sealed in ("21", "22"):
        with fmt.money_style("INR"), figure_style(sealed):
            assert values.band("inr", 480_000, 520_000) == "₹0.0–0.1 Cr"
            assert values.band("inr", 559_000_000, 585_000_000) == "₹55.9–58.5 Cr"
