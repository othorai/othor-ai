# SPDX-License-Identifier: Apache-2.0
"""0.61.17: a figure a model writes as a multiple, a part or a vague amount ("doubled", "by a
third", "several crore") is a figure too: it must be in what the model was given."""

from __future__ import annotations

import pytest

from othor.ai.guards import numbers_grounded, numerals
from othor.ai.slots import Slots, problems


@pytest.mark.parametrize(
    "text",
    [
        "Net revenue doubled in October.",
        "Orders are doubling.",
        "Late payments tripled.",
        "Freight halved.",
        "Freight fell by half.",
        "South carries half of the orders.",
        "Costs rose by a third.",
        "Two-thirds of customers went quiet.",
        "A quarter of the orders are late.",
        "Three quarters of the book is with four customers.",
        "A tenfold rise in returns.",
        "A ten-fold rise in returns.",
        "A dozen customers stopped ordering.",
        "Dozens of orders are late.",
        "Returns are twice the usual.",
        "Returns are three times the usual.",
        "About ½ of the orders.",
        "Several crore at stake.",
        "Hundreds of orders are late.",
        "A few lakh at stake.",
        "Millions at stake.",
    ],
)
def test_a_figure_in_disguise_must_be_in_the_input(text: str) -> None:
    assert not numbers_grounded(text, {"line": "Net revenue, orders, returns, freight, South"})
    assert numbers_grounded(text, {"line": text})
    assert "number-word" in problems(text, Slots())
    assert "number-word" not in problems(text, Slots(), text)


def test_the_same_figure_said_another_way_is_grounded() -> None:
    assert numbers_grounded("It doubled.", {"line": "twice the usual"})
    assert numbers_grounded("Down by a half.", {"line": "it halved"})
    assert not numbers_grounded("It tripled.", {"line": "it doubled"})


@pytest.mark.parametrize(
    "text",
    [
        "The first half of the year was steady.",
        "In the second half of the year, look at freight.",
        "This quarter, and the last quarter, need a look.",
        "It closes each quarter of the fiscal year.",
        "Look at the third customer, and the third week.",
        "Double-check the freight invoices.",
        "Othor AI asked twice.",
        "A few customers, several orders, and many checks.",
        "One question for you.",
        "The scaffold is in place, and the fold line too.",
        "Sort them by region.",
    ],
)
def test_everyday_words_are_not_figures(text: str) -> None:
    assert numbers_grounded(text, {"line": "nothing"}), text


def test_what_counts_as_a_numeral_elsewhere_is_unchanged() -> None:
    """The Business Model's catalogue and the uploaded files' readers use `numerals` alone."""
    assert numerals("it doubled by half") == set()
