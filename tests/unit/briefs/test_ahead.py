# SPDX-License-Identifier: Apache-2.0
"""v0.19 (M19.4): What's ahead, one row per headline number, built by code from forecasts.json."""

from __future__ import annotations

import copy
import datetime as dt
import re
from decimal import Decimal

from othor.briefs import ahead
from othor.engine.finding_charts import load
from othor.engine.store import Point

TODAY = dt.date(2026, 11, 1)

SPEC = {
    "metrics": {
        "net_revenue": {"name": "Net revenue", "unit": "inr", "grain": "month"},
        "dso": {"name": "DSO", "unit": "days", "grain": "month"},
        "metres": {"name": "Metres dispatched", "unit": "metres", "grain": "week"},
        "gm": {"name": "Gross margin", "unit": "inr", "grain": "month", "sources": ["MIS"]},
    },
    "suppressions": [
        {"key": "skarfab", "name": "Skarfab paused orders", "metrics": []},
        {"key": "diwali", "name": "Diwali week", "metrics": ["metres"]},
    ],
}


def _track(level: str = "high", source: str = "backtest") -> dict:
    return {"source": source, "n": 12, "inside": 10, "level": level, "typical_error_pct": "8"}


def _doc() -> dict:
    v2 = {"p10": "45000000", "p50": "48000000", "p90": "51000000"}
    return {
        "rows": [
            {"series": "net_revenue|month", "period": "2026-11-01", "v2": v2},
            {"series": "net_revenue|month", "period": "2026-12-01", "v2": v2},
            {
                "series": "dso|month",
                "period": "2026-11-01",
                "v2": {"p10": "40", "p50": "43", "p90": "46"},
            },
            {
                "series": "metres|week",
                "period": "2026-10-26",
                "v2": {"p10": "74778", "p50": "100000", "p90": "125290"},
            },
            {"series": "gm|month", "period": "2026-11-01", "v2": v2},
        ],
        "goals_v2": [
            {
                "metric": "net_revenue",
                "key": "fy_revenue",
                "probability": 5,
                "projection": "567000000",
                "p10": "541000000",
                "p90": "592000000",
                "target": "600000000",
                "by": "2027-03-31",
                "to_date": True,
                "direction": "at_least",
            }
        ],
        "parts": {
            "net_revenue|month": {
                "biggest_mover": {"name": "Invoiced value", "part_goes": "down"},
                "parts": [{"name": "Invoiced value", "p50": "48000000"}],
            }
        },
        "known_ahead": {
            "net_revenue|month": {
                "2026-11-01": [{"key": "skarfab", "name": "Skarfab paused orders", "effect": None}]
            },
            "metres|week": {
                "2026-10-26": [
                    {"key": "diwali", "name": "Diwali week", "effect": "1.4000"},
                    {"key": "skarfab", "name": "Skarfab paused orders", "effect": None},
                ]
            },
        },
        "selection": {
            "net_revenue|month": {
                "method": "ETS(A,N,N)",
                "baseline": "seasonal-naive",
                "mae": "0.73",
                "baseline_mae": "1",
                "periods": 11,
                "calibration": {"k": "1.2", "inside": 10, "of": 12},
            }
        },
        "track": {
            "net_revenue|month": _track("high"),
            "dso|month": _track("medium", "real"),
            "metres|week": _track("low"),
        },
        "abstain": {"gm|month": "source_stale"},
    }


def _points() -> list[Point]:
    out = [
        Point(
            "net_revenue",
            "month",
            "",
            None,
            dt.date(2025, 11, 1) + dt.timedelta(days=31 * i),
            Decimal("46000000"),
        )
        for i in range(12)
    ]
    out += [
        Point(
            "metres",
            "week",
            "",
            None,
            dt.date(2026, 8, 3) + dt.timedelta(weeks=i),
            Decimal("110000"),
        )
        for i in range(12)
    ]
    return out


VERSION = {"headline": ["net_revenue", "dso", "metres", "gm"], "goals": ["fy_revenue"]}


def _rows() -> dict[str, dict]:
    return {r["metric"]: r for r in ahead.rows(SPEC, VERSION, _doc(), _points(), today=TODAY)}


def test_a_goal_number_reads_its_goal():
    r = _rows()["net_revenue"]
    assert r["grain"] == "month"
    assert r["says"].startswith("₹56.7 Cr expected for FY27 (₹54.1–59.2 Cr)")
    assert "95% likely to miss the ₹60 Cr goal" in r["says"]
    assert "mostly lower invoiced value" in r["says"]


def test_a_monthly_number_with_no_goal_reads_next_month():
    r = _rows()["dso"]
    assert r["grain"] == "month" and r["says"] == "40–46 d expected in Nov"


def test_metres_read_whole_as_the_tile_writes_them():
    """0.28.4 (100-night test): "0.75–1.25 L m" beside the tile's "1,75,436 m"."""
    assert _rows()["metres"]["says"].startswith("74,778–1,25,290 m expected this week")
    assert ahead._one("metres", Decimal(74778)) == "74,778 m"
    assert ahead._one("metres", Decimal(175436)) == "1,75,436 m"


def test_an_abstain_says_why_with_no_number():
    r = _rows()["gm"]
    assert r["says"] is None and r["why"] == "Waiting for MIS to update"
    assert not re.search(r"\d", r["why"])
    assert "chart" not in r and "confidence" not in r


def test_the_three_words():
    rows = _rows()
    assert rows["net_revenue"]["confidence"]["word"] == "Reliable"
    assert rows["dso"]["confidence"]["word"] == "Fair"
    assert rows["metres"]["confidence"]["word"] == "Rough"
    assert rows["dso"]["confidence"]["why"].startswith("inside its range")
    assert rows["metres"]["confidence"]["why"].startswith("tested on its last")


def test_only_a_weak_forecast_ends_with_a_warning():
    """0.42 (owner, 27 Nov 2026): no confidence word on the row; "low" ends its sentence with a
    plain warning, "medium" and "high" add nothing; an abstain has none."""
    rows = _rows()
    assert ahead.weak(rows["metres"]) == "a rough estimate"
    assert ahead.weak(rows["dso"]) is None and ahead.weak(rows["net_revenue"]) is None
    assert ahead.weak(rows["gm"]) is None
    assert not re.search(r"\d", ahead.WEAK["low"])


def test_the_i_holds_how_sure_then_how_it_was_made():
    r = _rows()["net_revenue"]
    about = ahead.about(r)
    labels = [k for k, _ in about]
    assert labels[0] == "How sure" and about[0][1][0].isupper()
    assert about[0][1][1:] == r["confidence"]["why"][1:]
    assert "How it’s made" in labels and labels[-1] == "In detail"
    assert dict(about)["In detail"] == r["depth"]["technical"]
    assert ahead.about(_rows()["gm"]) == []


def test_a_pattern_listing_numbers_is_on_its_row_one_listing_none_once_under():
    rows = _rows()
    assert "includes Diwali week" in rows["metres"]["says"]
    assert all("Skarfab" not in (r.get("says") or "") for r in rows.values())
    note = ahead.note(SPEC, _doc(), list(rows.values()))
    assert note == (
        "Known ahead for the whole business: Skarfab paused orders (its effect not yet measured)."
    )


def test_drivers_and_patterns_only_when_stored():
    d = _doc()
    d.pop("parts")
    d.pop("known_ahead")
    r = {x["metric"]: x for x in ahead.rows(SPEC, VERSION, d, _points(), today=TODAY)}
    assert "mostly" not in r["net_revenue"]["says"] and "includes" not in r["metres"]["says"]
    assert ahead.note(SPEC, d, list(r.values())) is None


def test_the_depth_is_plain_first_and_the_terms_only_in_technical():
    dp = _rows()["net_revenue"]["depth"]
    assert dp["method"] == (
        "It follows the recent level, 27% more accurate on this number's own past than one that "
        "repeats the same period last year."
    )
    assert "widened 1.2×" in dp["range"]
    assert dp["technical"].startswith("ETS(A,N,N) · 80% range (P10–P90)")


JARGON = re.compile(r"\b(P10|P50|P90|ETS|MAE|RMSE|sigma|σ|quantile|calibration|naive)\b", re.I)


def test_no_jargon_on_the_surface():
    rows = _rows()
    for r in rows.values():
        for text in (r.get("says"), r.get("why"), (r.get("confidence") or {}).get("why")):
            assert not JARGON.search(text or ""), text
        for k in ("method", "range", "last", "changed"):
            assert not JARGON.search((r.get("depth") or {}).get(k) or "")
    assert not JARGON.search(ahead.note(SPEC, _doc(), list(rows.values())) or "")


def test_the_chart_runs_actuals_into_the_forecast_with_its_range():
    c = load(_rows()["net_revenue"]["chart"])
    actual, fc = c.series
    assert actual.id == "actual" and len(actual.points) == 12
    assert fc.style == "dotted" and fc.points[0] == actual.points[-1]
    assert c.band is not None


def test_deterministic_and_the_input_is_untouched():
    d = _doc()
    before = copy.deepcopy(d)
    a = ahead.rows(SPEC, VERSION, d, _points(), today=TODAY)
    b = ahead.rows(SPEC, VERSION, d, _points(), today=TODAY)
    assert a == b and d == before


def test_at_most_six_and_only_active_numbers():
    spec = copy.deepcopy(SPEC)
    spec["metrics"]["dso"]["status"] = "retired"
    r = ahead.rows(spec, VERSION, _doc(), _points(), today=TODAY)
    assert [x["metric"] for x in r] == ["net_revenue", "metres", "gm"]


def test_a_brief_with_no_headline_numbers_follows_its_first_confirmed_numbers():
    """v0.19 fix (15 Nov 2026, indigo2): a brief whose owner chose no headline numbers shows its
    first confirmed numbers with data; What's ahead and the forecasts follow those tiles."""
    from othor.briefs.assemble import FIRST_METRICS, tile_metrics

    metrics = {k: {**m, "status": "active"} for k, m in SPEC["metrics"].items()}
    spec = {**SPEC, "metrics": metrics, "order": ["gm", "net_revenue", "dso", "metres"]}
    pts = _points()  # data for net_revenue and metres only
    assert tile_metrics(spec, {"headline": ["dso"]}, pts) == ["dso"]  # chosen: as chosen
    assert tile_metrics(spec, {"headline": []}, pts) == ["net_revenue", "metres"][:FIRST_METRICS]


def test_counts_read_as_whole_numbers():
    """15 Nov 2026 (indigo2): "Active customers: 105.8–122.2 expected" became "106–122"."""
    assert ahead._band("count", "105.8", "122.2") == "106–122"
    assert ahead._one("count", "114.4") == "114"


def _freight() -> tuple[dict, dict, list[Point]]:
    """Freight per litre (#171): a ₹ rate near ₹3.6 a litre, weekly."""
    spec = {"metrics": {"fpl": {"name": "Freight per litre", "unit": "inr", "grain": "week"}}}
    doc = {
        "rows": [
            {
                "series": "fpl|week",
                "period": "2026-11-02",
                "v2": {"p10": "3.03", "p50": "3.62", "p90": "4.22"},
            }
        ],
        "track": {"fpl|week": _track("medium")},
    }
    pts = [
        Point("fpl", "week", "", None, dt.date(2026, 8, 10) + dt.timedelta(weeks=i), Decimal("3.5"))
        for i in range(12)
    ]
    return spec, doc, pts


def test_a_small_rate_keeps_its_paise_and_its_range_bar():
    """#171: '₹3–4 expected this week' and a range bar at 0.0000 (₹3.6 in crore)."""
    from othor.briefs import values

    spec, doc, pts = _freight()
    (r,) = ahead.rows(spec, {"headline": ["fpl"]}, doc, pts, today=TODAY)
    assert r["says"].startswith("₹3.03–4.22 expected in the week of 2 Nov")
    card = r["card"]
    assert (card["expected"], card["low"], card["high"]) == ("₹3.62", "₹3.03", "₹4.22")
    assert card["at"] == {"expected": "3.6200", "low": "3.0300", "high": "4.2200"}
    c = load(r["chart"])
    assert c.unit.scale == "none" and c.series[0].points[-1][1] == 3.5  # drawn in rupees
    with values.figure_style("2"):  # a run sealed before replays as it was
        (old,) = ahead.rows(spec, {"headline": ["fpl"]}, doc, pts, today=TODAY)
        assert old["card"]["at"]["expected"] == "0.0000"


def test_the_driver_agrees_with_the_goal_outcome():
    """100-night test (30 Nov 2026): "77% likely to miss … mostly higher invoiced value" read as a
    contradiction; the part that moved most is named only when it explains the outcome."""
    from othor.briefs import rules
    from othor.briefs.ahead import _driver

    up = {"parts": {"s": {"biggest_mover": {"part_goes": "up", "name": "Invoiced value"}}}}
    down = {"parts": {"s": {"biggest_mover": {"part_goes": "down", "name": "Invoiced value"}}}}
    miss = {"probability": 23, "direction": "at_least"}
    reach = {"probability": 80, "direction": "at_least"}
    assert _driver(up, "s", miss) is None
    assert _driver(down, "s", miss) == "mostly lower invoiced value"
    assert _driver(up, "s", reach) == "mostly higher invoiced value"
    assert _driver(down, "s", reach) is None
    assert _driver(up, "s", {"probability": 80, "direction": "at_most"}) is None
    assert _driver(up, "s", None) == "mostly higher invoiced value"  # no goal: as before
    with rules.brief_rules("7"):
        assert _driver(up, "s", miss) == "mostly higher invoiced value"  # replays as it was


def test_0435_the_metres_chart_says_metres_as_the_card_does():
    """0.43.5 (the 100-night run of 2 Dec): What's ahead drew metres in lakh with no unit
    ("Actual · 1.8 L", an axis of "0.5 L / 1.0 L / 1.5 L") beside a card of "1,00,034 m"."""
    from othor.charts.svg import render_svg

    c = load(_rows()["metres"]["chart"])
    assert c.unit.type == "metres" and c.unit.scale == "none"
    assert max(v for _, v in c.series[0].points) > 50_000  # whole metres, not lakh
    svg = render_svg(c, (360, 150))
    assert " L<" not in svg and " m<" in svg


def test_0435_a_run_sealed_before_keeps_its_lakh_metres():
    from othor.briefs.values import figure_style

    with figure_style("6"):
        c = load(_rows()["metres"]["chart"])
    assert c.unit.scale == "l"


def test_0472_a_forecast_that_only_repeats_the_last_value_is_said_to_be_no_forecast():
    """The ABG demo run #0329: What's ahead showed ₹6.25 Cr, 1,03,056 litres, 2.9× and 19 d,
    each the last actual to the digit, because the chosen method was the plain baseline that
    repeats the last value. Rules 11 say there is no trusted forecast yet instead."""
    from othor.briefs import rules

    doc = _doc()
    doc["selection"]["metres|week"] = {
        "method": "naive",
        "baseline": "naive",
        "mae": "1",
        "baseline_mae": "1",
        "periods": 11,
        "calibration": {"k": "1"},
    }
    with rules.brief_rules("11"):
        r = {x["metric"]: x for x in ahead.rows(SPEC, VERSION, doc, _points(), today=TODAY)}
    assert r["metres"]["says"] is None
    assert r["metres"]["why"] == ahead.ABSTAIN["naive"]
    assert not re.search(r"\d", r["metres"]["why"]) and ":" not in r["metres"]["why"]
    # a goal's own forecast is not this row's: net revenue still reads its goal
    assert r["net_revenue"]["says"]
    # an issue made by rules 10 keeps its words (replay)
    with rules.brief_rules("10"):
        old = {x["metric"]: x for x in ahead.rows(SPEC, VERSION, doc, _points(), today=TODAY)}
    assert old["metres"]["says"]


def test_a_percent_card_and_its_range_are_one_group():
    """#333 (quality check, 7 Dec 2026): a sample's First-pass QC read '95.8%' on the card beside
    '92–99%' in the line: the card grouped money only. From figure style 14 a value and its range
    are one group for every unit; a run sealed before keeps its own card."""
    from othor.briefs import ahead, values

    args = ({}, "percent", "First-pass QC", 0.958, 0.924, 0.993, None, None, None)
    line = values.ahead_band("percent", 0.924, 0.993, among=(0.958,))
    card = ahead._card(*args)
    assert (card["expected"], card["low"], card["high"]) == ("96%", "92%", "99%")
    assert line == "92–99%"
    with values.figure_style("13"):
        old = ahead._card(*args)
    assert old["expected"] == "95.8%"


def test_a_small_count_keeps_the_decimal_its_tile_shows():
    """#334 (quality check, 7 Dec 2026): a number defined as a count in points read 'Lapse rate
    (%) 3 expected (2–4)' beside its tile's 3.5: What's ahead made every count whole, the tile
    (`values.text`) a count under 100 to one decimal. From figure style 14 one rule for both; a
    count of 100 or more stays whole, a run sealed before keeps its own."""
    from othor.briefs import values

    assert values.text("count", 3.5) == "3.5"
    assert values.ahead_value("count", 3.47, among=(2.41, 4.62)) == "3.5"
    assert values.ahead_band("count", 2.41, 4.62, among=(3.47,)) == "2.4–4.6"
    assert values.ahead_value("count", 1200.4, among=(1100, 1300)) == "1,200"
    with values.figure_style("13"):
        assert values.ahead_value("count", 3.47, among=(2.41, 4.62)) == "3"
