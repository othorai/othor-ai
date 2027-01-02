# SPDX-License-Identifier: Apache-2.0
"""A member's forecasts (Members 3.0, 0.50; M50.12): the night forecasts each part at least one
member covers (a value of a breakdown of a number in their part), by the same method as the
company's numbers, capped at 60 series a company, with no model and no clock. Pure: the same
points give the same document, byte for byte."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.briefs import scope
from othor.engine.forecast import covered
from othor.engine.forecast import store as fstore
from othor.engine.store import Point
from othor.ontology.areas import OTHER
from othor.ontology.compiler.api import canonical

SPEC = {
    "metrics": {
        "net_revenue": {
            "name": "Net revenue",
            "area": "Sales",
            "breakdowns": ["region", "customer"],
            "status": "active",
            "grain": "month",
            "kind": "flow",
        },
        "orders": {
            "name": "Orders",
            "area": "Sales",
            "breakdowns": ["region"],
            "status": "active",
            "grain": "day",
            "kind": "flow",
        },
        "cash_balance": {
            "name": "Cash",
            "area": "Finance",
            "breakdowns": [],
            "status": "active",
            "grain": "day",
            "kind": "snapshot",
        },
        "dispatch_time": {
            "name": "Dispatch time",
            "area": "Operations",
            "breakdowns": ["plant"],
            "status": "active",
            "grain": "day",
            "kind": "flow",
        },
        "win_rate": {
            "name": "Win rate",
            "area": "Sales",
            "breakdowns": ["region"],
            "status": "needs_source",
        },
    },
    "breakdowns": {"region": {}, "customer": {"entity": True}, "plant": {}},
}
NORTH = {"areas": ["Sales"], "metrics": None, "only": {"region": ["North"]}}
PLUS = {**NORTH, "adds": [{"metric": "dispatch_time", "only": {"plant": ["Coimbatore"]}}]}


def test_the_parts_members_cover() -> None:
    got = covered.parts(SPEC, [PLUS])
    assert got == [
        {"metric": "dispatch_time", "breakdown": "plant", "value": "Coimbatore"},
        {"metric": "net_revenue", "breakdown": "region", "value": "North"},
        {"metric": "orders", "breakdown": "region", "value": "North"},
    ]
    # two members on one part: once; an admin, nothing stored, or no places: none
    assert covered.parts(SPEC, [NORTH, NORTH]) == covered.parts(SPEC, [NORTH])
    assert covered.parts(SPEC, [None, {"nothing": True}, {"areas": ["Sales"]}]) == []


def test_every_area_and_other_numbers_as_the_pages_read_them() -> None:
    """#479: a member who covers every area (None), and one who covers "Other numbers" (the
    numbers with no area), get the parts their pages show (`briefs.scope.metric_in`)."""
    spec = {**SPEC, "metrics": {**SPEC["metrics"]}}
    spec["metrics"]["returns"] = {**SPEC["metrics"]["orders"], "name": "Returns", "area": None}
    switches = {"company_totals": False, "shared_numbers": True, "can_suggest": True}
    only = {"region": ["North"]}

    def names(areas: list[str] | None) -> set[str]:
        sc = {"areas": areas, "only": only, **switches}
        got = {p["metric"] for p in covered.parts(spec, [sc])}
        assert all(scope.metric_in(spec, sc, k) for k in got)
        return got

    assert names(None) == {"net_revenue", "orders", "returns"}
    assert names([OTHER]) == {"returns"}
    assert names(["Sales"]) == {"net_revenue", "orders"}
    assert names([]) == set()  # single numbers only: no area at all


def test_the_cap() -> None:
    many = {"areas": ["Sales"], "only": {"region": [f"R{i:03d}" for i in range(80)]}}
    got = covered.parts(SPEC, [many])
    series = sum(len(fstore.grains(SPEC["metrics"][p["metric"]])) for p in got)
    assert series <= covered.CAP == 60
    assert got == sorted(got, key=lambda p: (p["metric"], p["breakdown"], p["value"]))


def _points() -> list[Point]:
    out = []
    start = dt.date(2025, 1, 6)
    for i in range(70):
        d = start + dt.timedelta(weeks=i)
        for v, scale in (("North", 1.0), ("South", 2.0)):
            out.append(
                Point(
                    "orders",
                    "week",
                    "region",
                    v,
                    d,
                    Decimal(str(round((100 + i + 7 * (i % 4)) * scale, 2))),
                )
            )
    out.append(Point("orders", "week", "region", "East", start, Decimal("5")))
    return out


def test_a_part_is_forecast_like_the_company_numbers_and_the_same_twice() -> None:
    parts = [
        {"metric": "orders", "breakdown": "region", "value": "North"},
        {"metric": "orders", "breakdown": "region", "value": "East"},
    ]
    one = covered.doc(SPEC, dt.date(2026, 5, 11), _points(), parts)
    two = covered.doc(SPEC, dt.date(2026, 5, 11), list(reversed(_points())), parts)
    assert canonical(one) == canonical(two)
    key = "orders|week|region=North"
    assert len(one["horizon"][key]) == fstore.PAGE_AHEAD
    assert one["selection"][key]["method"]
    # a part with too little history says why, and has no forecast
    assert one["abstain"]["orders|week|region=East"] == "short_history"
    assert "orders|week|region=East" not in one["horizon"]
    assert one["parts"] == parts and one["format"] == covered.FORMAT
