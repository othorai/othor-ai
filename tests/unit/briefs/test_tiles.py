# SPDX-License-Identifier: Apache-2.0
"""Headline tiles (decided 5 Nov 2026): the value of the last complete period and one comparison,
named: band first (distance from the nearest band edge), then the goal, then the last period
("no change" under 0.5%). Before 8 weeks of history: "N days of history · trend and band from
<date>" (10j). A stale source: "as of Fri" (10l). The sparkline is a ChartSpec."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.briefs import tiles
from othor.charts.spec import ChartSpec
from othor.engine.store import Point

RUN = dt.date(2026, 11, 1)
SPEC = {
    "metrics": {
        "net_revenue": {"name": "Net revenue", "unit": "inr", "grain": "month", "kind": "flow"},
        "dso": {"name": "DSO", "unit": "days", "grain": "month", "kind": "flow"},
        "cash": {"name": "Cash", "unit": "inr", "grain": "day", "kind": "snapshot"},
    }
}


def _months(metric, values, start=dt.date(2025, 11, 1)):
    out, d = [], start
    for v in values:
        out.append(Point(metric, "month", "", None, d, Decimal(str(v))))
        d = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    return out


def _rec(metric, period, lo, hi, grain="month"):
    return {
        "series": f"{metric}|{grain}",
        "metric": metric,
        "grain": grain,
        "period": period,
        "point": str((lo + hi) / 2),
        "lower": str(lo),
        "upper": str(hi),
        "as_of": "2026-09-30",
    }


def test_band_first_measured_from_the_nearest_edge():
    pts = _months("net_revenue", [45e6] * 11 + [46_200_000])
    rec = [_rec("net_revenue", "2026-10-01", 46_728_592, 49_000_000)]
    t = tiles.tile(SPEC, "net_revenue", pts, rec, [], RUN)
    assert t["label"] == "Net revenue · Oct" and t["value"] == "₹4.62 Cr"
    # figure style 11 (#295): the usual-range words, never "−1% vs band"; brief rules 19 (owner,
    # 20 Dec 2026): its short words beside them, for a second number in the brief's line
    assert t["comparison"] == {
        "kind": "band",
        "text": "1% below its usual range",
        "short": "1% below",
    }
    from othor.briefs import rules

    with rules.brief_rules("18"):  # an issue made by 0.61.0 keeps its bytes
        old = tiles.tile(SPEC, "net_revenue", pts, rec, [], RUN)
        assert old["comparison"] == {"kind": "band", "text": "1% below its usual range"}
    assert t["role"] == "negative"
    inside = tiles.tile(
        SPEC, "net_revenue", pts, [_rec("net_revenue", "2026-10-01", 4e7, 5e7)], [], RUN
    )
    assert inside["comparison"] == {"kind": "band", "text": "within its usual range"}
    chart = ChartSpec.from_json(t["chart"])
    assert chart.kind == "sparkline" and len(chart.series[0].points) == 12 and chart.band


def test_a_miss_that_rounds_to_zero_is_in_band_never_minus_zero():
    """0.33.1 (the 100-night run, 38 nights): "−0% vs band"."""
    pts = _months("net_revenue", [45e6] * 11 + [46_200_000])
    just_under = [_rec("net_revenue", "2026-10-01", 46_210_000, 49_000_000)]
    t = tiles.tile(SPEC, "net_revenue", pts, just_under, [], RUN)
    assert t["comparison"] == {"kind": "band", "text": "within its usual range"}
    assert t["role"] == "neutral"
    just_over = [_rec("net_revenue", "2026-10-01", 40_000_000, 46_190_000)]
    assert tiles.tile(SPEC, "net_revenue", pts, just_over, [], RUN)["comparison"]["text"] == (
        "within its usual range"
    )


def test_a_month_close_tomorrow_is_one_day():
    """0.33.1 (the 100-night run, 29 Sep): "September close in 1 days"."""
    from othor.briefs import consequence

    f = {"detector": "net_hiding_gross", "metric": "net_revenue", "slots": {}, "text": {}}
    assert consequence.of(f, SPEC, dt.date(2026, 9, 29))["text"] == "September close in 1 day"
    assert consequence.of(f, SPEC, dt.date(2026, 9, 30))["text"] == "September close today"
    assert consequence.of(f, SPEC, dt.date(2026, 9, 2))["text"] == "September close in 28 days"


def test_then_the_goal_then_the_last_period():
    pts = _months("dso", [50] * 11 + [46])
    goal = [{"metric": "dso", "target": "45", "on_track": True, "aggregate": "value"}]
    assert tiles.tile(SPEC, "dso", pts, [], goal, RUN)["comparison"] == {
        "kind": "goal",
        "text": "on track for 45 d · vs target",  # its unit (0.48)
    }
    off = [{**goal[0], "on_track": False}]
    assert (
        tiles.tile(SPEC, "dso", pts, [], off, RUN)["comparison"]["text"]
        == "target 45 d · vs target"
    )
    flat = _months("dso", [50] * 11 + [50.1])
    assert tiles.tile(SPEC, "dso", flat, [], [], RUN)["comparison"] == {
        "kind": "period",
        "text": "no change vs Sep",
    }
    up = _months("dso", [50] * 11 + [52])
    assert tiles.tile(SPEC, "dso", up, [], [], RUN)["comparison"]["text"] == "+4% vs Sep"


def test_first_days_and_stale():
    days = [
        Point("cash", "day", "", None, RUN - dt.timedelta(days=i), Decimal("21000000"))
        for i in (3, 2, 1)
    ]
    t = tiles.tile(SPEC, "cash", days, [], [], RUN)
    assert t["comparison"] == {
        "kind": "history",
        "text": "3 days of history · trend and usual range from 24 Dec",
    }
    s = tiles.tile(SPEC, "cash", days, [], [], RUN, stale_as_of={"cash": dt.date(2026, 10, 30)})
    assert s["stale"] == "as of Fri"


# --- 0.48 "One figure, one place": a tile's figures by the one formatter (figure style 9) -------

SHARE = {"metrics": {"mix": {"name": "Premium mix", "unit": "percent", "grain": "month"}}}


def test_a_share_moves_in_points_never_a_percent_of_itself():
    """40% → 42% is '+2 points vs Sep', never '+5% vs Sep' (a relative change of a share)."""
    pts = _months("mix", [0.40] * 11 + [0.42])
    assert tiles.tile(SHARE, "mix", pts, [], [], RUN)["comparison"]["text"] == "+2 points vs Sep"
    down = _months("mix", [0.40] * 11 + [0.385])
    assert tiles.tile(SHARE, "mix", down, [], [], RUN)["comparison"]["text"] == (
        "−1.5 points vs Sep"
    )
    flat = _months("mix", [0.40] * 11 + [0.4001])
    assert tiles.tile(SHARE, "mix", flat, [], [], RUN)["comparison"]["text"] == "no change vs Sep"


def test_a_share_outside_its_band_is_points_from_the_edge():
    pts = _months("mix", [0.40] * 11 + [0.45])
    rec = [_rec("mix", "2026-10-01", Decimal("0.38"), Decimal("0.42"))]
    assert tiles.tile(SHARE, "mix", pts, rec, [], RUN)["comparison"]["text"].startswith(
        "3 points above its usual range"
    )


def test_a_goal_target_in_days_is_never_money_and_keeps_its_unit():
    pts = _months("dso", [50] * 11 + [46])
    goal = [{"metric": "dso", "target": "45", "on_track": False, "aggregate": "value"}]
    text = tiles.tile(SPEC, "dso", pts, [], goal, RUN)["comparison"]["text"]
    assert text == "target 45 d · vs target" and "₹" not in text


def test_a_run_sealed_before_figure_style_9_keeps_its_tile_words():
    from othor.briefs.values import figure_style

    pts = _months("mix", [0.40] * 11 + [0.42])
    goal = [{"metric": "dso", "target": "45", "on_track": True, "aggregate": "value"}]
    with figure_style("8"):
        assert tiles.tile(SHARE, "mix", pts, [], [], RUN)["comparison"]["text"] == "+5% vs Sep"
        dso = tiles.tile(SPEC, "dso", _months("dso", [50] * 11 + [46]), [], goal, RUN)
    assert dso["comparison"]["text"] == "on track for 45 · vs target"
