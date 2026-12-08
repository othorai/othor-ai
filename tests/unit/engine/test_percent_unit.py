# SPDX-License-Identifier: Apache-2.0
"""A number named as a percent but set as a count (#334, owner 7 Dec 2026: Larkmoor's "Lapse rate
(%) 3 expected (2–4)" beside a tile showing 3.5): the Business Model's checks suggest the unit
percent, as a Home proposal like "Same number twice". A draft until the owner accepts it (rule
6); what Accept writes is computed by code: the unit, and for a number kept in points (3.5 for
3.5%) its figures and its goals' targets divided by 100, as a percent is stored (a share)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

from othor.engine.proposals import percent_named
from othor.engine.store import Point


def _series(metric: str, values: list[str]) -> list[Point]:
    out, d = [], dt.date(2026, 4, 1)
    for v in values:
        out.append(Point(metric, "month", "", None, d, Decimal(v)))
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def _m(name: str, unit: str = "count", **kw: object) -> dict[str, object]:
    return {"name": name, "status": "active", "unit": unit, **kw}


SPEC = {
    "metrics": {
        "lapse": _m("Lapse rate (%)", formula={"op": "*", "args": [{"metric": "a"}, {"lit": 100}]}),
        "otd_share": _m(
            "On-time delivery percentage", measure={"agg": "avg", "expr": {"col": "x"}}
        ),
        "rows_pct": _m("Late rows (%)", measure={"agg": "count"}),
        "share": _m("Repeat buyers percent"),
        "orders": _m("Orders"),
        "margin": _m("Gross margin (%)", unit="percent"),
        "gone": {**_m("Old rate (%)"), "status": "declined"},
    },
}


def test_a_count_named_as_a_percent_is_suggested_once_per_number() -> None:
    pts = _series("lapse", ["3.1", "3.5"]) + _series("otd_share", ["93.6", "94"])
    pts += _series("rows_pct", ["12", "14"]) + _series("share", ["0.31", "0.35"])
    pts += _series("orders", ["120", "130"])
    got = percent_named(SPEC, pts)
    # a count of rows in points can't be divided through: left out (Accept would show it wrong)
    assert got == [("lapse", True), ("otd_share", True), ("share", False)]


def test_accept_writes_the_unit_and_a_share_and_its_goal(session_factory, two_companies):
    from othor.core.tenancy import tenant_scope
    from othor.engine import proposals
    from othor.engine.models import Proposal
    from othor.ontology import service
    from othor.ontology.types import validate_body

    cid, _ = two_companies
    now = dt.datetime(2026, 12, 7, 21, tzinfo=dt.UTC)
    base = {"grain": "month", "status": "active", "unit": "count"}
    lapses = {
        **base,
        "name": "Lapses",
        "table": {"source": "erp_db", "schema": "erp_db", "table": "policies"},
        "measure": {"agg": "count"},
        "date": "lapse_date",
        "listed": False,
    }
    formula = {"op": "*", "args": [{"metric": "lapses", "missing": "zero"}, {"lit": 100}]}
    lapse = {**base, "name": "Lapse rate (%)", "formula": formula}
    goal = {
        "name": "Lapse rate under 3% a month by 31 Mar",
        "metric": "lapse",
        "target": "3",
        "direction": "at_most",
        "by": "2027-03-31",
    }
    with session_factory() as s, tenant_scope(cid):
        service.apply(
            s,
            [
                service.put("metric", "lapses", validate_body("metric", lapses), {"t": 1}),
                service.put("metric", "lapse", validate_body("metric", lapse), {"t": 1}),
                service.put("goal", "lapse_3", validate_body("goal", goal), {"t": 1}),
            ],
            actor="t",
            reason="t",
            allow_empty=True,
        )
        service.confirm(s, actor="t")
        run = SimpleNamespace(id=None)
        spec = {"metrics": {"lapse": lapse}}
        pts = _series("lapse", ["3.1", "3.5"])
        (p,) = proposals.percent_unit(s, run, spec, pts)
        assert p.kind == "percent_unit" and p.status == "open"
        assert p.text == "Lapse rate (%) is set as a count. Show it as a percent?"
        assert not any(ch.isdigit() for ch in p.evidence["line"])  # no number in its words
        assert proposals.percent_unit(s, run, spec, pts) == []  # asked once
        # nothing changes until the owner accepts (rule 6)
        rec = next(r for r in service.current(s) if r.key == "lapse")
        assert rec.body["unit"] == "count"
        proposals.decide(s, p, accept=True, actor="t", now=now)
        cur = {r.key: r for r in service.current(s)}
        assert cur["lapse"].body["unit"] == "percent"
        assert cur["lapse"].body["formula"] == {"op": "/", "args": [formula, {"lit": 100}]}
        assert cur["lapse_3"].body["target"] == "0.03"
        assert cur["lapses"].body["unit"] == "count"  # its parts untouched
        assert s.query(Proposal).one().status == "accepted"
