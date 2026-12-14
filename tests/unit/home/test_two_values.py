# SPDX-License-Identifier: Apache-2.0
"""Owner, 27 Nov 2026 (the Business Model document preview): a change row never says "Today: 1%
→ 1%". Two different values that read the same get one more decimal, as Sweep's words do; two
equal values leave the line out (the document's change list and Change with Othor AI's card)."""

from __future__ import annotations

from decimal import Decimal

from othor.home import changes as hc


def test_two_values_that_read_alike_get_one_more_decimal() -> None:
    assert hc.two_values("percent", [Decimal("0.014"), Decimal("0.006")], ["1%", "1%"]) == (
        "1.4%",
        "0.6%",
    )
    assert hc.two_values("days", [Decimal("41.24"), Decimal("41.31")], ["41 d", "41 d"]) == (
        "41.2 d",
        "41.3 d",
    )
    # different text stays as it was; equal values stay equal (the line is then left out)
    assert hc.two_values("days", [Decimal("40"), Decimal("41")], ["40 d", "41 d"]) == (
        "40 d",
        "41 d",
    )
    assert hc.two_values("percent", [Decimal("0.01"), Decimal("0.01")], ["1%", "1%"]) == (
        "1%",
        "1%",
    )
    assert hc.two_values("inr", [None, Decimal("5")], ["—", "₹5"]) == ("—", "₹5")


def test_a_line_whose_two_sides_read_the_same_is_left_out() -> None:
    rows = [("Returns rate", "1%", "1%"), ("DSO", "41 d", "38 d")]
    assert hc.moved(rows) == [("DSO", "41 d", "38 d")]
    e = hc.Effect()
    e.values = rows
    assert hc.value_lines(e) == ["DSO today: 41 d → 38 d"]
