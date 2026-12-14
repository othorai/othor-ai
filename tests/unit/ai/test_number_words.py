# SPDX-License-Identifier: Apache-2.0
"""#118: a number a model writes as a word is checked like a numeral (non-negotiable 1)."""

from __future__ import annotations

import pytest

from othor.ai.guards import numbers_grounded, numerals


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Fourteen customers went quiet", {"14"}),
        ("twenty-one days late", {"21"}),
        ("three hundred metres", {"300"}),
        ("Seventy two orders", {"72"}),
        ("two lakh at stake", {"2"}),  # the unit is a unit, as "2 L" in the input
        ("one question for Priya Menon", set()),  # a lone "one" is not a figure
        ("None of them, often, someone", set()),
        ("₹4.62 Cr in Oct", {"4.62"}),
    ],
)
def test_number_words_are_numerals(text: str, want: set[str]) -> None:
    assert numerals(text) == want


def test_a_spelled_out_number_not_in_the_input_is_caught() -> None:
    assert not numbers_grounded("Fourteen customers stopped ordering.", {"line": "13 customers"})
    assert numbers_grounded("Fourteen customers stopped ordering.", {"line": "14 customers"})
    assert numbers_grounded("Three accounts carry it.", {"title": "three accounts carry 72%"})


def test_a_different_scale_is_not_the_same_number() -> None:
    """ "2 L" is 2 lakh. The coefficient 2 is in the input either way; the scale is not free."""
    assert numbers_grounded("Two lakh at stake.", {"line": "₹2 L"})
    assert numbers_grounded("₹4.62 Cr in Oct.", {"line": "₹4.62 Cr"})
    # the same amount, but the model did the formatting: code writes every figure
    assert not numbers_grounded("About 2 lakh.", {"value": 200_000})
    assert not numbers_grounded("Two crore at stake.", {"line": "₹2 L"})
    assert not numbers_grounded("5 million orders.", {"n": 5})
    assert not numbers_grounded("₹2 L crore at stake.", {"line": "₹2 L"})
    # "12 m" is metres, not millions, so the sentence stays a plain 12
    assert numbers_grounded("12 m of cloth.", {"line": "12 m"})
