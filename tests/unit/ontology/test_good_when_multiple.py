# SPDX-License-Identifier: Apache-2.0
"""#174 (27 Nov 2026): Good when's range treated every ratio as a share, so a range for a
multiple (primary ÷ tinting, best between 2.2× and 3.6×) was shown as 220–360% and a typed 2.2
was stored as 0.022. A ratio whose range or usual level leaves 0–1 is a multiple: shown and typed
as itself ('2.2–3.6×'), never ×100. A stored range keeps its value (the ratio itself), so nothing
stored is read differently; a share range reads as before."""

from __future__ import annotations

from decimal import Decimal

import pytest

from othor.ontology import good_direction as gd
from othor.web import direction_view as dv

TIMES = {"unit": "ratio", "name": "Primary ÷ tinting", "kind": "flow"}
SHARE = {"unit": "ratio", "name": "On-time share", "kind": "flow"}


def test_a_multiple_range_reads_as_a_multiple() -> None:
    assert gd.range_text(TIMES, Decimal("2.2"), Decimal("3.6")) == "2.2–3.6×"
    assert gd.range_text(TIMES, Decimal("0.8"), Decimal("1.5")) == "0.8–1.5×"


def test_a_share_range_reads_as_before() -> None:
    assert gd.range_text(SHARE, Decimal("0.9"), Decimal("0.97")) == "90–97%"
    assert gd.range_text({"unit": "percent"}, Decimal("0.03"), Decimal("0.05")) == "3–5%"


def test_the_form_shows_a_multiple_as_itself() -> None:
    assert dv._input(TIMES, Decimal("2.2"), times=True) == "2.2"
    assert dv._input(SHARE, Decimal("0.95")) == "95"
    assert dv.unit_word(TIMES, times=True) == "×"
    assert dv.unit_word(SHARE) == "%"


@pytest.mark.parametrize(
    ("low", "high", "times", "want"),
    [
        ("2.2", "3.6", True, (Decimal("2.2"), Decimal("3.6"))),  # the form said ×
        ("2.2×", "3.6x", False, (Decimal("2.2"), Decimal("3.6"))),  # typed with the sign
        ("90", "97", False, (Decimal("0.9"), Decimal("0.97"))),  # a share, as before
    ],
)
def test_typed_ends_are_stored_as_the_ratio(low, high, times, want) -> None:
    assert dv.parse(TIMES if times else SHARE, "range", low, high, times=times) == want


def test_a_stored_multiple_range_makes_the_form_a_multiple() -> None:
    body = {**TIMES, "good_when": "range", "good_low": "2.2", "good_high": "3.6"}
    assert gd.multiple(body, body["good_low"], body["good_high"])
    assert not gd.multiple(SHARE, "0.9", "0.97")
    assert not gd.multiple({"unit": "percent"}, "2", "3")
