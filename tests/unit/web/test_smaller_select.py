# SPDX-License-Identifier: Apache-2.0
"""Sweep › Smaller changes (0.42, owner 25 Nov 2026): which of the night's stored results are
listed. Real changes that cleared the night's bar but were stopped only by the money floor: under
the floor, with no money linked, or good news. Read from the stored results, nothing re-tested;
the owner's known patterns, mutes and snoozes apply; one row per change. Pure."""

from __future__ import annotations

import datetime as dt
from typing import Any

from othor.web import smaller_view as sm

TODAY = dt.date(2026, 11, 2)
SPEC: dict[str, Any] = {
    "detectors": {"fdr_q": "0.01", "materiality_inr": "500000"},
    "order": ["net_sales", "scans", "first_pass", "orders", "freight_km"],
    "metrics": {
        "net_sales": {
            "name": "Net sales",
            "unit": "inr",
            "kind": "flow",
            "headline": True,
            "breakdowns": ["product", "zone"],
        },
        "scans": {
            "name": "Painter scans",
            "unit": "count",
            "kind": "flow",
            "breakdowns": ["product"],
        },
        "first_pass": {"name": "First-pass batches", "unit": "percent", "kind": "flow"},
        "orders": {"name": "Orders", "unit": "count", "kind": "flow", "family": "sales"},
        "order_value": {"name": "Order value", "unit": "inr", "kind": "flow", "family": "sales"},
        "freight_km": {
            "name": "Freight per km",
            "unit": "inr",
            "kind": "flow",
            "components": ["freight", "km"],
        },
        "aov": {
            "name": "Average order value",
            "unit": "ratio",
            "kind": "flow",
            "components": ["order_value", "orders"],
        },
    },
}


def res(metric: str = "scans", **kw: Any) -> dict[str, Any]:
    """A stored result as `Result.as_json` writes it: by default a step stopped by the floor."""
    value = kw.pop("value", None)
    breakdown = kw.pop("breakdown", "product" if value else "")
    out: dict[str, Any] = {
        "detector": "changepoint",
        "version": "5",
        "series": [f"{metric}|week|{breakdown}|{value or ''}"],
        "metric": metric,
        "breakdown": breakdown,
        "breakdown_value": value,
        "window": ["2026-10-12", "2026-11-01"],
        "statistic": "4.1",
        "p_value": "0.000100000000",
        "q_value": "0.004000000000",
        "effect": "0.2",
        "strong": True,
        "direction": "down",
        "money": None,
        "money_basis": "",
        "entities": [],
        "slots": {
            "before": "100",
            "after": "80",
            "change_week": "2026-10-12",
            "weeks_held": 3,
            "unit": "count",
        },
        "evidence": [],
        "state_hint": "assessed",
        "reasons": [],
        "reconstructed_only": False,
        "params": {},
        "eligible": True,
        "reason": "below materiality",
        "passed": False,
        "family": metric,
    }
    out.update(kw)
    return out


def pick(results: list[dict[str, Any]], **kw: Any) -> list[tuple[str, str]]:
    got = sm.select(results, SPEC, today=TODAY, **kw)
    return [
        (p["kind"], p["finding"]["metric"] + ":" + str(p["finding"]["breakdown_value"]))
        for p in got
    ]


def test_a_change_under_the_floor_with_no_money_or_good_is_listed_by_its_kind() -> None:
    rs = [
        res("scans"),  # no money linked
        res("freight_km", money="75000.00", money_basis="2% of Freight at risk", direction="up"),
        res(
            "first_pass",
            direction="up",
            params={"at_risk_direction": "good: up, as its good-direction setting wants"},
            slots={
                "before": "0.5",
                "after": "0.8",
                "change_week": "2026-10-12",
                "weeks_held": 3,
                "unit": "percent",
                "good_news": True,
            },
        ),
    ]
    assert pick(rs) == [
        ("nomoney", "scans:None"),
        ("floor", "freight_km:None"),
        ("good", "first_pass:None"),
    ]


def test_only_what_cleared_the_bar_and_was_stopped_by_the_floor() -> None:
    rs = [
        res("scans", q_value="0.020000000000"),  # over the night's bar: chance
        res("scans", q_value=None),
        res("orders", reason="no signal", p_value="0.200000000000"),
        res("orders", reason="not significant after FDR (q 0.3)"),
        res("orders", reason=None, passed=True),  # a finding: Sweep's, not this page's
        res("orders", eligible=False, reason="not eligible"),
        res("orders", slots={"kind": "goal"}),  # where the year will land: never a change
    ]
    assert pick(rs) == []


def test_a_watched_number_and_a_move_inside_its_range_are_not_listed() -> None:
    rs = [
        res("scans", params={"at_risk_direction": "watched: down, by its good-direction setting"}),
        res("orders", params={"at_risk_direction": "inside its range"}),
        res("first_pass", money="0.00"),  # nothing at risk: no change worth a row
    ]
    assert pick(rs) == []


def test_a_plug_ins_own_pool_is_not_read_here() -> None:
    """An outside signal's move comes through its own hook (the Outside rows), never from here."""
    assert pick([res("scans", detector="outside_moved")]) == []


def test_known_patterns_mutes_and_snoozes_hold_rows_back() -> None:
    spec = {
        **SPEC,
        "suppressions": [
            {
                "key": "diwali",
                "name": "Diwali",
                "metrics": ["orders"],
                "confirmed": True,
                "window": {"kind": "range", "start": "2026-10-05", "end": "2026-10-20"},
            }
        ],
    }
    one, two, three = res("orders"), res("scans"), res("first_pass")
    rows = sm.select([one, two, three], spec, today=TODAY)
    assert [p["finding"]["metric"] for p in rows] == ["scans", "first_pass"]  # Business Model order
    fp_scans = next(p["finding"]["fingerprint"] for p in rows if p["finding"]["metric"] == "scans")
    pat_first = next(p["finding"] for p in rows if p["finding"]["metric"] == "first_pass")
    from othor.engine.findings import pattern_of

    held = sm.select(
        [one, two, three],
        spec,
        today=TODAY,
        mutes=[{"pattern": pattern_of(pat_first)}],
        snoozes=[{"fingerprint": fp_scans, "until": "2026-11-05"}],
    )
    assert held == []
    back = sm.select(
        [two], spec, today=TODAY, snoozes=[{"fingerprint": fp_scans, "until": "2026-11-01"}]
    )
    assert [p["finding"]["metric"] for p in back] == ["scans"]  # its snooze ended


def test_one_row_per_change_the_total_keeps_it() -> None:
    rs = [res("scans", value="Dryseal"), res("scans"), res("scans", value="Weathercoat")]
    got = sm.select(rs, SPEC, today=TODAY)
    assert len(got) == 1 and got[0]["finding"]["breakdown_value"] is None
    assert got[0]["finding"]["slots"]["also_in"] == ["Dryseal", "Weathercoat"]


def test_under_the_floor_is_largest_first_and_the_order_is_stable() -> None:
    rs = [
        res("freight_km", money="75000.00"),
        res("orders", money="210000.00", family="orders"),
        res("scans"),
    ]
    a = sm.select(rs, SPEC, today=TODAY)
    b = sm.select(list(reversed(rs)), SPEC, today=TODAY)
    assert [p["finding"]["metric"] for p in a] == ["scans", "orders", "freight_km"]
    assert [p["finding"]["fingerprint"] for p in a] == [p["finding"]["fingerprint"] for p in b]


def test_each_row_carries_its_words_from_the_computed_values() -> None:
    got = sm.select([res("scans", value="Dryseal")], SPEC, today=TODAY)[0]
    text = got["finding"]["text"]
    assert text["title"] == "Painter scans in Dryseal stepped down in the week of 12 Oct"
    assert text["line"].startswith("From 100 to 80, held for 3 weeks")  # no '.0' (#294)


def test_othor_ai_suggests_the_rupee_number_that_would_size_a_change() -> None:
    """Code picks it from the Business Model's names, units and breakdowns (no model needed):
    the number's own ₹ part, else a ₹ number of its family, else the headline ₹ number that has
    the same breakdown; none for a ₹ number or one already linked."""
    assert sm.suggest_link(SPEC, "aov", "") == "order_value"
    assert sm.suggest_link(SPEC, "orders", "") == "order_value"
    assert sm.suggest_link(SPEC, "scans", "product") == "net_sales"
    assert sm.suggest_link(SPEC, "first_pass", "plant") is None  # no ₹ number by plant
    assert sm.suggest_link(SPEC, "first_pass", "") == "net_sales"
    assert sm.suggest_link(SPEC, "net_sales", "") is None
    linked = {
        **SPEC,
        "metrics": {
            **SPEC["metrics"],
            "scans": {**SPEC["metrics"]["scans"], "at_stake": {"metric": "net_sales"}},
        },
    }
    assert sm.suggest_link(linked, "scans", "product") is None
