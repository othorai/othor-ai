# SPDX-License-Identifier: Apache-2.0
"""#350 (figure style 22): a money range is written in the unit its ends need, never in crore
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
    with fmt.money_style("INR"), figure_style("22"):
        assert values.band("inr", lo, hi, like=like) == want


def test_a_dollar_range_too() -> None:
    with fmt.money_style("USD"), figure_style("22"):
        assert values.band("inr", 48_000, 52_000) == "$48–52K"


def test_a_run_sealed_before_keeps_its_words() -> None:
    with fmt.money_style("INR"), figure_style("21"):
        assert values.band("inr", 480_000, 520_000) == "₹0.0–0.1 Cr"
        assert values.band("inr", 559_000_000, 585_000_000) == "₹55.9–58.5 Cr"
