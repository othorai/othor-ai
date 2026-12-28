# SPDX-License-Identifier: Apache-2.0
"""A balance paid off part-way through a week or month: the customer has no row after it, so the
period closes at nothing for them, not at the last balance they had."""

from __future__ import annotations

import dataclasses
import datetime as dt
import uuid
from decimal import Decimal

import pytest

from othor.engine.compute import OTHER, Inputs, compute
from othor.engine.orchestrator import load_inputs
from othor.engine.store import Point, RunFiles
from othor.ontology.compiler.build import _derived_sql

D = dt.date
RUN = D(2026, 11, 2)
OCT = D(2026, 10, 1)
DAYS = [D(2026, 10, d) for d in range(1, 32)]


def _day(who: str | None, day: dt.date, value: int | None, metric: str = "rec") -> Point:
    v = None if value is None else Decimal(value)
    return Point(metric, "day", "customer" if who else "", who, day, v)


def _inputs(points: list[Point], agg: str = "sum", cap: int = 50) -> Inputs:
    rec = {"type": "base", "status": "active", "kind": "snapshot", "agg": agg}
    spec = {
        "metrics": {"rec": {**rec, "grain": "day", "source": "erp"}},
        "order": ["rec"],
        "breakdowns": {"customer": {"name": "Customer", "cap": cap}},
        "forecast": {"headline": []},
        "unmapped_checks": [],
        "sources": {"erp": {"id": "x", "kind": "mysql", "dialect": "mysql"}},
    }
    return Inputs(RUN, "nightly", None, spec, "h", {"erp": {"status": "read"}}, points)


def _month(inp: Inputs, metric: str = "rec") -> dict[str | None, Decimal | None]:
    return {
        p.breakdown_value: p.value
        for p in compute(inp).points
        if p.metric == metric and p.grain == "month" and p.period == OCT
    }


def _paid_on_the_7th() -> list[Point]:
    pts = [_day("B", d, 100) for d in DAYS]
    pts += [_day("A", d, 900) for d in DAYS[:6]]
    return pts + [_day(None, d, 1000 if d.day <= 6 else 100) for d in DAYS]


def test_a_customer_who_paid_closes_the_month_at_zero() -> None:
    got = _month(_inputs(_paid_on_the_7th()))
    assert got == {None: 100, "A": 0, "B": 100}
    assert got["A"] + got["B"] == got[None]  # type: ignore[operator]


def test_the_week_they_paid_closes_at_zero_and_later_weeks_have_no_row() -> None:
    weeks = {
        p.period: p.value
        for p in compute(_inputs(_paid_on_the_7th())).points
        if p.grain == "week" and p.breakdown_value == "A"
    }
    assert weeks == {D(2026, 9, 28): 900, D(2026, 10, 5): 0}


def test_an_average_has_no_value_for_a_customer_with_nothing_left() -> None:
    assert _month(_inputs(_paid_on_the_7th(), agg="avg")) == {None: 100, "B": 100}


def test_nights_the_source_was_not_read_pay_nobody_off() -> None:
    pts = [p for p in _paid_on_the_7th() if p.period.day <= 6]  # nothing read after the 6th
    assert _month(_inputs(pts)) == {None: 1000, "A": 900, "B": 100}


@pytest.mark.parametrize("nothing", [None, 0])
def test_everyone_paid(nothing: int | None) -> None:
    pts = [_day("A", d, 900) for d in DAYS[:6]]
    pts += [_day(None, d, 900 if d.day <= 6 else nothing) for d in DAYS]
    assert _month(_inputs(pts)) == {None: nothing, "A": 0}


def test_a_breakdown_not_read_on_the_last_day_keeps_its_own_last_day() -> None:
    """The total is still 1,000, so the customers weren't paid: they weren't captured."""
    pts = [_day("A", d, 900) for d in DAYS[:6]] + [_day("B", d, 100) for d in DAYS[:6]]
    pts += [_day(None, d, 1000) for d in DAYS]
    assert _month(_inputs(pts)) == {None: 1000, "A": 900, "B": 100}


def test_an_unknown_balance_on_the_last_day_stays_unknown() -> None:
    pts = [_day("B", d, 100) for d in DAYS] + [_day("A", d, 900) for d in DAYS[:6]]
    pts += [_day("A", DAYS[-1], None)] + [_day(None, d, 100) for d in DAYS]
    assert _month(_inputs(pts))["A"] is None


def test_the_rest_of_the_customers_close_at_zero_too() -> None:
    pts = [_day("B", d, 100) for d in DAYS] + [_day("A", d, 900) for d in DAYS[:6]]
    pts += [_day(None, d, 1000 if d.day <= 6 else 100) for d in DAYS]
    assert _month(_inputs(pts, cap=1)) == {None: 100, "B": 100, OTHER: 0}


def test_a_run_sealed_with_the_old_rule_replays_with_it() -> None:
    old = dataclasses.replace(_inputs(_paid_on_the_7th()), rollups=1)
    assert _month(old) == {None: 100, "A": 900, "B": 100}


def test_a_manifest_that_names_no_rule_was_made_by_the_old_one(tmp_path) -> None:
    doc = {"run_date": "2026-11-02", "kind": "nightly", "spec_hash": "h", "sources": {}}
    files = RunFiles(tmp_path, uuid.uuid4())
    assert load_inputs(files, {}, doc).rollups == 1
    assert load_inputs(files, {}, {**doc, "rollups": 2}).rollups == 2


def test_a_derived_share_reads_the_same_closing_balance() -> None:
    """A still owes 1,000, but paid the 900 that was over 60 days old on the 7th."""
    formula = {"op": "/", "args": [{"metric": "over_60"}, {"metric": "rec"}]}
    sql = _derived_sql(
        "share", formula, "month", "customer", {"over_60": "snapshot", "rec": "snapshot"}
    )
    pts = [_day("A", d, 1000) for d in DAYS] + [_day(None, d, 1000) for d in DAYS]
    pts += [_day("A", d, 900, "over_60") for d in DAYS[:6]]
    pts += [_day(None, d, 900 if d.day <= 6 else 0, "over_60") for d in DAYS]
    inp = _inputs(pts)
    inp.spec["metrics"]["over_60"] = inp.spec["metrics"]["rec"]
    inp.spec["metrics"]["share"] = {
        "type": "derived",
        "status": "active",
        "components": ["over_60", "rec"],
        "queries": {"month:customer": sql},
        "sources": ["erp"],
    }
    inp.spec["order"] = ["over_60", "rec", "share"]
    assert _month(inp, "share") == {"A": 0}
