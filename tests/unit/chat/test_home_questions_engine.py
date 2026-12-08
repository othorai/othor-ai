# SPDX-License-Identifier: Apache-2.0
"""0.43, the tester's Home and Sweep: no "move together" question for numbers built from the
same records or moving in lockstep; every "Could not run" says why and the next step."""

from __future__ import annotations

from decimal import Decimal

from othor.ontology import suggest as sg
from othor.web.sweep_view import cannot_run_why


def test_numbers_from_the_same_rows_are_no_pair_question() -> None:
    metrics = {
        "net_revenue": {"table": {"stable_key": "inv"}},
        "total_invoiced": {"table": {"stable_key": "inv"}},
        "expenses": {"table": {"stable_key": "exp"}},
    }
    assert sg._same_records(metrics, "net_revenue", "total_invoiced")
    assert not sg._same_records(metrics, "net_revenue", "expenses")


def test_lockstep_is_one_number_twice() -> None:
    a = [Decimal(x) for x in (100, 120, 90, 150, 140, 160)]
    b = [x * Decimal("1.18") for x in a]  # incl. GST: the same number in a fixed ratio
    assert sg._lockstep(a, b)
    c = [Decimal(x) for x in (10, 9, 12, 11, 15, 13)]
    assert not sg._lockstep(a, c)


def test_could_not_run_says_why_and_next_step() -> None:
    why, step = cannot_run_why("net_hiding_gross", {"eligible_total": 0})
    assert "split by region" in why and step is not None and step[0] == "Add a breakdown →"
    why, step = cannot_run_why("rising_variance", {"eligible_total": 0})
    assert "each day" in why and step is not None
    why, step = cannot_run_why("changepoint", {"eligible_total": 3})
    assert "history" in why and step is None
    why, step = cannot_run_why("something_new", {})
    assert why and step is not None
