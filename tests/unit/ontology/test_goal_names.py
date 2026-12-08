# SPDX-License-Identifier: Apache-2.0
"""#178 (owner, 27 Nov 2026): a goal's name follows its target when the target changes ("DSO
under 45 days" → "DSO under 42 days"), found by code in the unit's own words; no model."""

from __future__ import annotations

from decimal import Decimal

import pytest

from othor.ontology.goal_names import name_line, renamed


@pytest.mark.parametrize(
    ("name", "unit", "old", "new", "want"),
    [
        ("DSO under 45 days", "days", "45", "42", "DSO under 42 days"),
        ("DSO under 45 d", "days", "45", "42", "DSO under 42 d"),
        ("Dispatch within 6 hours", "hours", "6", "5.5", "Dispatch within 5.5 hours"),
        (
            "Net revenue ₹60 Cr this year",
            "inr",
            "600000000",
            "650000000",
            "Net revenue ₹65 Cr this year",
        ),
        ("Net revenue 60 crore", "inr", "600000000", "625000000", "Net revenue 62.5 crore"),
        ("Margin at least 40%", "percent", "0.4", "0.42", "Margin at least 42%"),
        ("On-time 95 percent", "ratio", "0.95", "0.97", "On-time 97 percent"),
        ("2,27,200 orders in FY27", "count", "227200", "250000", "2,50,000 orders in FY27"),
        ("DSO under 3.5 days", "days", "3.5", "4", "DSO under 4.0 days"),
    ],
)
def test_the_old_target_is_swapped_in_its_own_words(name, unit, old, new, want) -> None:
    assert renamed(name, unit, Decimal(old), Decimal(new)) == want


@pytest.mark.parametrize(
    ("name", "unit", "old", "new"),
    [
        ("Keep DSO low", "days", "45", "42"),  # no figure
        ("DSO under 45 days", "days", "45", "45"),  # no change
        ("DSO under 50 days", "days", "45", "42"),  # another figure
        ("45 days, not 45 days", "days", "45", "42"),  # twice: can't tell which
        ("Margin at least 40 days", "percent", "0.4", "0.42"),  # not the unit's words
        ("FY45 DSO", "days", "45", "42"),  # part of a word
    ],
)
def test_left_as_it_is(name, unit, old, new) -> None:
    assert renamed(name, unit, Decimal(old), Decimal(new)) is None


def test_the_line() -> None:
    assert name_line("DSO under 45 days", "DSO under 42 days") == (
        "Name: DSO under 45 days → DSO under 42 days"
    )
