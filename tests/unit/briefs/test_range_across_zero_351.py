# SPDX-License-Identifier: Apache-2.0
"""#351 (figure style 24): a range from a negative to a positive number is never said as one
figure ('−3%' for −3% to 3%); a range whose ends really are one figure still is. A run sealed
before keeps its words."""

from __future__ import annotations

import pytest

from othor.briefs import values
from othor.briefs.values import figure_style
from othor.core import fmt


@pytest.mark.parametrize(
    ("unit", "lo", "hi", "want"),
    [
        ("percent", -0.03, 0.03, "−3–3%"),
        ("count", -12, 12, "−12–12"),
        ("days", -2, 2, "−2–2 d"),
        ("inr", -24_300_000, 23_800_000, "−₹2.43 Cr to ₹2.38 Cr"),  # as #350 writes it
    ],
)
def test_a_range_across_zero_keeps_both_ends(unit, lo, hi, want) -> None:  # type: ignore[no-untyped-def]
    with fmt.money_style("INR"), figure_style("24"):
        assert values.band(unit, lo, hi) == want


@pytest.mark.parametrize(
    ("unit", "lo", "hi", "want"),
    [
        ("percent", 1, 1, "100%"),
        ("days", 2, 2, "2 d"),
        ("inr", 58_000_000, 58_000_000, "₹5.8 Cr"),
    ],
)
def test_ends_that_are_one_figure_are_still_said_once(unit, lo, hi, want) -> None:  # type: ignore[no-untyped-def]
    with fmt.money_style("INR"), figure_style("24"):
        assert values.band(unit, lo, hi) == want


def test_a_run_sealed_before_keeps_its_words() -> None:
    for sealed in ("21", "22", "23"):
        with fmt.money_style("INR"), figure_style(sealed):
            assert values.band("percent", -0.03, 0.03) == "−3%"
