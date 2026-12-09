# SPDX-License-Identifier: Apache-2.0
"""A scale is part of the number (non-negotiable 1, public PR #83): "₹2 L" in the input does not
let a model write "2 crore", and a bare 5 does not let it write "5 million". The guard used to
compare coefficients only. The same hole was open on the slot path ("{n1} crore" on a lakh).

The second half holds the other side: sentences that say the input's own figures, in the forms
the money formatter writes (₹4.62 Cr, ₹9.8 L, $1.2M, $58K) or in words, still pass."""

from __future__ import annotations

import pytest

from othor.ai.guards import numbers_grounded
from othor.ai.slots import Slots, keep_clean, problems

# ---- the gap: a scale the input does not give the figure -------------------------------------


@pytest.mark.parametrize(
    ("output", "inputs"),
    [
        ("Two crore at stake.", {"line": "₹2 L"}),
        ("₹2 crore at stake.", {"line": "₹2 L"}),
        ("₹2 Cr at stake.", {"line": "₹2 L"}),
        ("₹2Cr at stake.", {"line": "₹2 L"}),  # glued, as a model may write it
        ("₹2 L crore at stake.", {"line": "₹2 L"}),  # a second scale on top of the first
        ("5 million orders.", {"n": 5}),
        ("Five million orders.", {"n": 5}),
        ("$5M in orders.", {"n": 5}),
        ("$5 billion in orders.", {"line": "$5M"}),
        ("$58M owed.", {"line": "$58K"}),
        ("₹9.8 crore this month.", {"line": "₹9.8 L this month"}),
    ],
)
def test_a_scale_the_input_does_not_give_is_caught(output: str, inputs: dict[str, object]) -> None:
    assert not numbers_grounded(output, inputs)


def test_a_scaled_amount_does_not_excuse_the_same_digit_elsewhere() -> None:
    # 200000 is 2 lakh, but nothing in the input says 2 regions (the input has 3)
    assert not numbers_grounded("2 lakh across 2 regions.", {"v": 200_000, "regions": 3})


@pytest.mark.parametrize(
    ("sentence", "value", "label"),
    [
        ("{n1} crore still open.", "₹2 L", "Open orders: ₹2 L"),
        ("{n1} Cr still open.", "₹2 L", "Open orders: ₹2 L"),
        ("{n1} million orders.", "5", "Orders: 5"),
        ("{n1}M in orders.", "5", "Orders: 5"),
        ("{n1} lakh in orders.", "5", "Orders: 5"),
    ],
)
def test_a_scale_the_model_adds_to_a_slot_drops_the_sentence(
    sentence: str, value: str, label: str
) -> None:
    s = Slots()
    s.new(value, label)
    assert problems(sentence, s) == ["unit"]


def test_a_slot_the_input_said_in_one_scale_cannot_take_another() -> None:
    s = Slots()
    slotted = s.text("Open orders came to 5 million.")
    assert slotted == "Open orders came to {n1} million."
    assert problems("Open orders came to {n1} billion.", s) == ["unit"]
    assert problems("Open orders came to {n1} lakh.", s) == ["unit"]


# ---- no over-rejection: the input's own figures, in the forms the app writes -----------------


@pytest.mark.parametrize(
    ("output", "inputs"),
    [
        ("₹4.62 Cr in Oct.", {"line": "₹4.62 Cr"}),
        ("₹4.62 crore in Oct.", {"line": "₹4.62 Cr"}),
        ("Two lakh at stake.", {"line": "₹2 L"}),
        ("₹2 lakh at stake.", {"line": "₹2 L"}),
        ("Sales reached ₹9.8 L across 3 regions, up 12%.", {"t": "₹9.8 L · 3 regions · +12%"}),
        ("$1.2M this quarter.", {"line": "$1.2M"}),
        ("$1.2 million this quarter.", {"line": "$1.2M"}),
        ("$58K owed by 4 customers.", {"line": "$58K", "n": 4}),
        ("5 million orders.", {"line": "5 million orders"}),
        ("Three thousand orders.", {"n": 3000}),
        ("5,000 orders.", {"n": 5000}),
        ("12 m of cloth.", {"line": "12 m"}),  # metres, not millions
        ("Fourteen customers stopped ordering.", {"line": "14 customers"}),
        ("Revenue fell 8% on 1 Nov 2026.", {"pct": "8%", "date": "2026-11-01"}),
        ("Plan B: call the 3 largest accounts.", {"n": 3}),
        ("The Q4 target holds.", {"q": "Q4"}),
        ("One question for you.", {}),
        ("Revenue held steady.", {}),
    ],
)
def test_the_inputs_own_figures_still_pass(output: str, inputs: dict[str, object]) -> None:
    assert numbers_grounded(output, inputs)


@pytest.mark.parametrize(
    "text",
    [
        "Revenue $1.2M, up from $980K last month.",
        "Open orders: ₹4.62 Cr, ₹9.8 L overdue.",
        "Open orders came to 5 million across 3 regions.",
        "Spend was 1.5B in total.",
    ],
)
def test_a_slotted_sentence_written_back_as_given_passes(text: str) -> None:
    s = Slots()
    slotted = s.text(text)
    assert problems(slotted, s) == []
    kept, dropped = keep_clean(slotted, s, grounded_in={"line": text})
    assert (kept, dropped) == (text, 0)


def test_a_slot_with_its_own_scale_passes_bare() -> None:
    s = Slots()
    s.new("₹2 L", "Open orders: ₹2 L")
    assert problems("{n1} still open.", s) == []


def test_one_value_in_two_scales_is_two_slots() -> None:
    s = Slots()
    slotted = s.text("Revenue $1.2M; returns 1.2k.")
    assert slotted == "Revenue ${n1}M; returns {n2}k."
    assert problems("Returns ${n2}M.", s) == ["unit"]  # the thousand moved to millions
    assert problems("Revenue ${n1}M.", s) == []
