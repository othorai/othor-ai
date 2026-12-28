# SPDX-License-Identifier: Apache-2.0
"""v0.19 (M19.4): What's ahead, one row per headline number, built by code from forecasts.json."""

from __future__ import annotations

import copy
import datetime as dt
import re
from decimal import Decimal

import pytest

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
        more = r.get("why_more") or {}
        for text in (
            r.get("says"),
            r.get("why"),
            (r.get("confidence") or {}).get("why"),
            *more.values(),
        ):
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


def _no_forecast(why: str, metric: str = "gm", listed: bool = True) -> dict:
    """The row of a headline number its forecast says nothing for, `why` the stored reason. The
    number is on the forecast step's list (`definitions`) unless `listed` is False."""
    doc = _doc()
    doc["abstain"] = {f"{metric}|{SPEC['metrics'][metric]['grain']}": why}
    if listed:
        doc["definitions"] = {metric: {"hash": None, "since": None}}
    rows = ahead.rows(SPEC, VERSION, doc, _points(), today=TODAY)
    return next(r for r in rows if r["metric"] == metric)


def _shared_run(a: str, b: str) -> int:
    """The most words in a row two sentences share."""
    x, y = re.findall(r"[\w']+", a.lower()), re.findall(r"[\w']+", b.lower())
    best = 0
    for i in range(len(x)):
        for j in range(len(y)):
            k = 0
            while i + k < len(x) and j + k < len(y) and x[i + k] == y[j + k]:
                k += 1
            best = max(best, k)
    return best


def test_rules_20_a_number_with_no_forecast_says_what_its_reason_means_and_what_next():
    """#327 (25 Dec 2026): on a phone, "No trusted forecast yet, …" under a number told the reader
    neither why nor what happens next. From brief rules 20 the row also says both, in plain words
    from code (`why_more`), read by its (i) on the page and the read-only link (the email and the
    PDF show the reason alone); a forecast's row has none."""
    rows = _rows()
    r = rows["gm"]
    assert r["says"] is None and r["why"] == "Waiting for MIS to update"
    more = r["why_more"]
    assert set(more) == {"means", "next"}
    assert "couldn’t read" in more["means"] and "whoever manages Data sources" in more["next"]
    assert ahead.about_why(r) == [
        ("What it means", more["means"]),
        ("What happens next", more["next"]),
    ]
    for f in ("net_revenue", "dso", "metres"):
        assert rows[f]["says"] and "why_more" not in rows[f] and ahead.about_why(rows[f]) == []
    # a weekly number waits for weeks, a monthly one for months
    assert "more weeks" in _no_forecast("short_history", "metres")["why_more"]["next"]
    assert "more months" in _no_forecast("short_history", "dso")["why_more"]["next"]
    # a number with no source named reads "its source"; what happens next names no source
    stale = _no_forecast("source_stale", "dso")
    assert stale["why"] == "Waiting for its source to update"
    assert stale["why_more"]["next"].endswith("ask whoever manages Data sources in Othor AI.")


@pytest.mark.parametrize("why", sorted(ahead.WHY_MORE))
def test_every_reason_a_row_shows_says_what_it_means_in_plain_words(why: str):
    """No figures, colons or jargon, every slot filled, and neither text says the reason
    again. Every reason has its words but a weekly-only goal's, which never reaches a row (its
    goal is set aside for the number's own next forecast)."""
    assert set(ahead.WHY_MORE) == set(ahead.ABSTAIN) - {"no_monthly_forecast"}
    r = _no_forecast(why)
    assert r["why"] == ahead.ABSTAIN[why].format(sources="MIS", periods="months")
    for text in r["why_more"].values():
        assert text[:1].isupper() and text.endswith("."), text
        assert "{" not in text and not re.search(r"\d", text), text
        assert not JARGON.search(text) and ":" not in text, text
        assert "'" not in text, text  # the brief's apostrophe is ’
        assert _shared_run(text, r["why"]) < 4, text


@pytest.mark.parametrize("why", ["period_over", "no_band"])
def test_a_goals_own_reason_still_reads_as_short_history_with_nothing_added(why: str):
    """A goal's own reason (goals_v2's period_over, no_band) reads as too little history, as
    before. That may not be why (its period or date may have passed), so nothing is added, even
    for a number on the forecast step's list with a year of months and no method tested on
    them."""
    doc = _doc()
    doc["goals_v2"][0] = {**doc["goals_v2"][0], "probability": None, "why": why}
    doc["definitions"] = {"net_revenue": {"hash": None, "since": None}}
    doc["selection"] = {}  # and no method tested on its months
    got = ahead.rows(SPEC, VERSION, doc, _points(), today=TODAY)
    r = next(x for x in got if x["metric"] == "net_revenue")
    assert r["says"] is None and r["why"] == ahead.ABSTAIN["short_history"]
    assert "why_more" not in r and ahead.about_why(r) == []


def test_a_reason_with_no_words_keeps_its_reason_alone():
    """A reason this code doesn't know reads as too little history and adds nothing, also for a
    number on the forecast step's list with no periods: the reason is stored, only unknown."""
    unknown = _no_forecast("a_reason_from_later")
    assert unknown["why"] == ahead.ABSTAIN["short_history"] and "why_more" not in unknown
    weekly = _no_forecast("no_monthly_forecast")
    assert weekly["why"] == ahead.ABSTAIN["no_monthly_forecast"] and "why_more" not in weekly


def test_rules_20_a_number_whose_source_wasnt_read_says_so():
    """Every point of a number whose source wasn't read is stale and the forecast step reads none,
    so it had no forecast and no reason of its own, and read as too little history. From rules 20
    it says its source wasn't read (the brief passes its stale numbers with the sources they wait
    for, `step.unread_sources`); rules 19 keeps the old words."""
    from othor.briefs import rules

    doc = _doc()
    doc["abstain"] = {}
    doc["rows"] = [r for r in doc["rows"] if not r["series"].startswith("gm|")]

    def made(spec: dict = SPEC, waits: list[str] | None = None) -> dict[str, dict]:
        stale = {"gm": ["MIS"] if waits is None else waits}
        got = ahead.rows(spec, VERSION, doc, _points(), today=TODAY, stale=stale)
        return {x["metric"]: x for x in got}

    r = made()
    assert r["gm"]["why"] == "Waiting for MIS to update"
    assert r["gm"]["why_more"]["means"].startswith("Othor AI couldn’t read this number’s data")
    # once the data is read the forecast is only worked out again: a young number or a recent
    # definition change still has none, so the words promise no forecast
    assert r["gm"]["why_more"]["next"].startswith(
        "The forecast is worked out again on the first night the data is read."
    )
    assert r["net_revenue"]["says"] and "why_more" not in r["net_revenue"]  # read tonight
    with rules.brief_rules("19"):
        old = made()
    assert old["gm"]["why"] == ahead.ABSTAIN["short_history"] and "why_more" not in old["gm"]
    # a number made from two sources waits for the one that wasn't read, not both
    two = {**SPEC, "metrics": {**SPEC["metrics"], "gm": {**SPEC["metrics"]["gm"]}}}
    two["metrics"]["gm"]["sources"] = ["ERP", "MIS"]
    gm = made(two)["gm"]
    assert gm["why"] == "Waiting for MIS to update"
    assert gm["why_more"]["next"].endswith("ask whoever manages Data sources in Othor AI.")
    assert made(two, waits=[])["gm"]["why"] == "Waiting for ERP and MIS to update"  # not known


def test_rules_20_a_stale_number_names_its_source_in_a_sentence_never_by_its_key():
    """No database key in plain copy: the row names each source it waits for as a two-systems
    card's stored words do (`also.run_names`: "the ERP", "the sales database", "the
    spreadsheet"), from the kinds the compiled spec lists, and what happens next names none. Two
    that read alike are said once, and one the spec doesn't list keeps its name. Before rules 20
    the reason held each name as the spec has it (replay)."""
    from othor.briefs import rules

    kinds = {"erp_db": "mysql", "sales_dw": "postgres", "MIS-Weekly": "gsheets", "Plan": "gsheets"}
    spec = {
        **SPEC,
        "sources": {k: {"kind": v} for k, v in kinds.items()},
        "metrics": {**SPEC["metrics"], "gm": {**SPEC["metrics"]["gm"], "sources": sorted(kinds)}},
    }
    doc = _doc()
    doc["abstain"] = {}
    doc["rows"] = [r for r in doc["rows"] if not r["series"].startswith("gm|")]

    def gm(waits: list[str]) -> dict:
        got = ahead.rows(spec, VERSION, doc, _points(), today=TODAY, stale={"gm": waits})
        return next(x for x in got if x["metric"] == "gm")

    one, two = gm(["sales_dw"]), gm(["erp_db", "sales_dw"])
    assert one["why"] == "Waiting for the sales database to update"
    assert two["why"] == "Waiting for the ERP and the sales database to update"
    assert gm(["MIS-Weekly", "Plan"])["why"] == "Waiting for the spreadsheet to update"
    assert (
        gm(["MIS-Weekly", "erp_db"])["why"] == "Waiting for the spreadsheet and the ERP to update"
    )
    # said once also when another source sits between the two
    apart = gm(["MIS-Weekly", "erp_db", "Plan"])
    assert apart["why"] == "Waiting for the spreadsheet and the ERP to update"
    # one the spec doesn't list keeps its name
    assert gm(["MIS-Weekly", "erp_db", "Plan", "old_fin"])["why"] == (
        "Waiting for the spreadsheet and the ERP and old_fin to update"
    )
    for row in (one, two):
        said = " ".join([row["why"], *row["why_more"].values()])
        assert not any(key in said for key in kinds), said
    # the reason as the forecast step would store it, with no list of what wasn't read: every
    # source of the number, in a sentence from rules 20 and as the spec has them before
    stored = {r["metric"]: r for r in ahead.rows(spec, VERSION, _doc(), _points(), today=TODAY)}
    assert stored["gm"]["why"] == (
        "Waiting for the spreadsheet and the ERP and the sales database to update"
    )
    with rules.brief_rules("19"):
        old = {r["metric"]: r for r in ahead.rows(spec, VERSION, _doc(), _points(), today=TODAY)}
    assert old["gm"]["why"] == "Waiting for MIS-Weekly and Plan and erp_db and sales_dw to update"


def test_rules_20_a_stale_number_with_a_goal_says_its_source_wasnt_read():
    """A stale number has no monthly forecast either, so its goal reads as forecast weekly only
    and is set aside (`no_monthly_forecast`); the row still says what it waits for."""
    doc = _doc()
    doc["abstain"] = {}
    doc["rows"] = [r for r in doc["rows"] if not r["series"].startswith("net_revenue|")]
    doc["goals_v2"][0] = {**doc["goals_v2"][0], "probability": None, "why": "no_monthly_forecast"}
    got = ahead.rows(SPEC, VERSION, doc, _points(), today=TODAY, stale={"net_revenue": ["ERP"]})
    r = next(x for x in got if x["metric"] == "net_revenue")
    assert r["says"] is None and r["why"] == "Waiting for ERP to update"
    assert r["why_more"]["next"].endswith("ask whoever manages Data sources in Othor AI.")


def test_rules_20_a_number_forecast_monthly_only_waits_months():
    """A monthly snapshot is forecast monthly only. With no monthly rows yet its row falls back to
    the week grain, but its forecast returns in months, so it says months; a monthly flow number
    is forecast weekly too, so its weekly row says weeks."""
    doc = _doc()
    doc["abstain"] = {}
    doc["rows"] = [r for r in doc["rows"] if not r["series"].startswith("dso|")]
    doc["definitions"] = {"dso": {"hash": None, "since": None}}  # on the forecast step's list

    def dso(kind: str) -> dict:
        spec = {**SPEC, "metrics": {**SPEC["metrics"], "dso": {**SPEC["metrics"]["dso"]}}}
        spec["metrics"]["dso"]["kind"] = kind
        return next(
            x
            for x in ahead.rows(spec, VERSION, doc, _points(), today=TODAY)
            if x["metric"] == "dso"
        )

    snapshot, flow = dso("snapshot"), dso("flow")
    assert snapshot["grain"] == "week" and snapshot["why"] == ahead.ABSTAIN["short_history"]
    assert "as more months of data come in" in snapshot["why_more"]["next"]
    assert "as more weeks of data come in" in flow["why_more"]["next"]


def test_rules_20_a_number_the_forecast_step_never_listed_keeps_its_reason_alone():
    """A new brief's first issue is made on Create from the last run's files, and that run
    forecast the numbers on its own list (the Ontology's headline and goal numbers, and the
    headline numbers of the briefs it knew). A headline number that wasn't on the list has no
    forecast and no reason: it reads as too little history, as before, but that is a guess, so
    nothing is added. The step keeps the definition of every number on its list
    (`definitions`)."""
    from othor.briefs import rules

    doc = _doc()
    doc["abstain"] = {}
    doc["rows"] = [r for r in doc["rows"] if not r["series"].startswith("dso|")]

    def dso() -> dict:
        got = ahead.rows(SPEC, VERSION, doc, _points(), today=TODAY)
        return next(x for x in got if x["metric"] == "dso")

    never = dso()
    assert never["says"] is None and never["why"] == ahead.ABSTAIN["short_history"]
    assert "why_more" not in never and ahead.about_why(never) == []
    doc["definitions"] = {"net_revenue": {"hash": None, "since": None}}  # another number's
    assert "why_more" not in dso()
    doc["definitions"]["dso"] = {"hash": None, "since": None}  # listed, with no periods yet
    assert dso()["why_more"]["means"].endswith("this number doesn’t have enough past yet.")
    with rules.brief_rules("19"):
        assert "why_more" not in dso()  # rules 19 never says more
    # a reason of the row's own needs no list: the forecast step or the brief found it
    assert "why_more" in _no_forecast("too_wide", "dso", listed=False)


def test_rules_20_the_forecast_steps_own_list_decides_who_is_short_of_history():
    """The real forecast step. A listed monthly number with seven months has no method to test
    yet and no stored reason: it is short of history, and says so. A number with three years of
    history that wasn't on the list reads the same reason, alone. Put on the list, the same
    number no longer reads as short of history: that was never why."""
    import math

    from othor.engine.forecast import store

    run = dt.date(2026, 11, 4)
    metric = {"status": "active", "grain": "month", "unit": "inr"}
    spec = {
        "metrics": {"young": {"name": "Young", **metric}, "old": {"name": "Old", **metric}},
        "forecast": {"headline": [], "goals": []},
        "suppressions": [],
    }

    def series(name: str, months: int, weeks: int) -> list[Point]:
        out = []
        for i in range(months):
            back = months - 1 - i  # months before October 2026, the last complete month
            m = dt.date(2026 - (back + 2) // 12, (9 - back) % 12 + 1, 1)
            v = 4_000_000 + 30_000 * i + 200_000 * math.sin(i)
            out.append(Point(name, "month", "", None, m, Decimal(round(v))))
        for i in range(weeks):
            w = dt.date(2026, 10, 26) - dt.timedelta(weeks=weeks - 1 - i)
            v = 1_000_000 + 2_000 * i + 50_000 * math.sin(i)
            out.append(Point(name, "week", "", None, w, Decimal(round(v))))
        return out

    points = series("young", 7, 30) + series("old", 36, 150)
    version = {"headline": ["young", "old"]}

    def made(also: tuple[str, ...]) -> dict[str, dict]:
        doc, _ = store.tonight(spec, run, points, kind="nightly", first=False, also=also)
        assert set(doc["definitions"]) == set(also) and not doc["abstain"]  # no reason stored
        return {r["metric"]: r for r in ahead.rows(spec, version, doc, points, today=run)}

    rows = made(("young",))
    assert rows["young"]["why"] == rows["old"]["why"] == ahead.ABSTAIN["short_history"]
    assert "as more months of data come in" in rows["young"]["why_more"]["next"]
    assert "why_more" not in rows["old"]
    assert made(("old", "young"))["old"].get("why") != ahead.ABSTAIN["short_history"]


@pytest.mark.parametrize(
    ("metric", "grain", "periods", "more"),
    [
        ("metres", "week", 9, True),
        ("metres", "week", 10, False),
        ("dso", "month", 12, True),
        ("dso", "month", 15, True),
        ("dso", "month", 16, False),
    ],
)
def test_rules_20_a_listed_number_with_periods_enough_to_test_keeps_its_reason_alone(
    metric: str, grain: str, periods: int, more: bool
):
    """With no reason stored and no method tested, too little history is taken as the reason only
    while the number has fewer periods than a method is always tested from: under 10 weeks, or 16
    months (the periods the plain baseline starts from, six or a year of months, then four to
    score; a monthly number can also be tested at 10 to 12 months, and counts as short of history
    there when it wasn't). A listed number with more and still no forecast may have another
    cause, so its row reads as too little history alone, as before."""
    spec = {**SPEC, "metrics": {**SPEC["metrics"], "dso": {**SPEC["metrics"]["dso"]}}}
    spec["metrics"]["dso"]["kind"] = "snapshot"  # forecast monthly only
    doc = _doc()
    doc["abstain"] = {}
    doc["rows"] = [r for r in doc["rows"] if not r["series"].startswith(f"{metric}|")]
    doc["definitions"] = {metric: {"hash": None, "since": None}}
    points = [p for p in _points() if p.metric != metric]
    for i in range(periods):
        period = (
            dt.date(2026, 8, 3) + dt.timedelta(weeks=i)
            if grain == "week"
            else dt.date(2025 + i // 12, i % 12 + 1, 1)
        )
        points.append(Point(metric, grain, "", None, period, Decimal(100 + i)))
    got = ahead.rows(spec, VERSION, doc, points, today=TODAY)
    r = next(x for x in got if x["metric"] == metric)
    assert r["says"] is None and r["why"] == ahead.ABSTAIN["short_history"]
    assert ("why_more" in r) is more


def test_rules_20_a_long_history_with_no_method_tested_is_not_short_of_history():
    """The real forecast step. A known pattern over nine of a number's last twelve weeks leaves
    too few to score, so no method is tested: the number has no forecast and no stored reason,
    with two years of history. Its row reads as too little history, as before, and adds nothing:
    that isn't why. A number with nine complete weeks in the same run is short of history, and
    says so; its breakdown's points, the running week and a week with no value aren't counted."""
    import math

    from othor.engine.forecast import store

    run = dt.date(2026, 12, 16)  # a Wednesday: the week of 14 Dec is running
    metric = {"status": "active", "grain": "week", "unit": "inr"}
    pause = {"kind": "range", "start": "2026-10-09", "end": "2026-12-01"}
    spec = {
        "metrics": {"long": {"name": "Long", **metric}, "new": {"name": "New", **metric}},
        "forecast": {"headline": ["long", "new"], "goals": []},
        "suppressions": [{"key": "pause", "name": "Paused orders", "window": pause}],
    }

    def weeks(name: str, n: int) -> list[Point]:
        out = []
        for i in range(n):
            w = dt.date(2026, 12, 7) - dt.timedelta(weeks=n - 1 - i)  # to the last complete week
            v = 1_000_000 + 2_000 * i + 50_000 * math.sin(i)
            out.append(Point(name, "week", "", None, w, Decimal(round(v))))
        return out

    points = weeks("long", 110) + weeks("new", 9)
    # as a run gives them: a breakdown's points, the running week (not yet complete) and a week
    # with no value
    points += [
        Point("new", "week", "customer", "A", p.period, p.value / 2) for p in weeks("new", 9)
    ]
    points.append(Point("new", "week", "", None, dt.date(2026, 12, 14), Decimal(1), complete=False))
    points.append(Point("new", "week", "", None, dt.date(2026, 10, 5), None))
    doc, _ = store.tonight(spec, run, points, kind="nightly", first=False)
    assert set(doc["definitions"]) == {"long", "new"}
    assert not doc["abstain"] and not doc["selection"]  # no reason stored, no method tested
    version = {"headline": ["long", "new"]}
    rows = {r["metric"]: r for r in ahead.rows(spec, version, doc, points, today=run)}
    assert rows["long"]["why"] == rows["new"]["why"] == ahead.ABSTAIN["short_history"]
    assert "why_more" not in rows["long"] and ahead.about_why(rows["long"]) == []
    assert "as more weeks of data come in" in rows["new"]["why_more"]["next"]
    # the pattern is the cause: without it the same number has a method tested
    plain, _ = store.tonight({**spec, "suppressions": []}, run, points, kind="nightly", first=False)
    assert "long|week" in plain["selection"]


def test_rules_20_a_number_with_a_method_tested_on_its_months_is_not_short_of_history():
    """The real forecast step. A monthly snapshot at zero every month has no monthly rows, so its
    row falls back to the week grain, where nothing is kept for it. With eleven months the step
    tested a method on its months and kept another reason there, so the row adds nothing. With
    nine it tested none, and with two it kept too little history itself, for its months: both
    rows say so, in months."""
    from othor.engine.forecast import store

    run = dt.date(2026, 12, 14)
    metric = {"status": "active", "grain": "month", "kind": "snapshot", "unit": "inr"}
    history = {"two": (2, 6), "nine": (9, 12), "eleven": (11, 12)}  # months and weeks of data
    spec = {
        "metrics": {name: {"name": name, **metric} for name in history},
        "forecast": {"headline": list(history), "goals": []},
        "suppressions": [],
    }
    points = []
    for name, (months, weeks) in history.items():
        for back in range(months):  # months before November 2026, the last complete month
            m = dt.date(2026 - (back + 1) // 12, (10 - back) % 12 + 1, 1)
            points.append(Point(name, "month", "", None, m, Decimal(0)))
        for back in range(weeks):  # weeks before the one of 7 December, the last complete week
            w = dt.date(2026, 12, 7) - dt.timedelta(weeks=back)
            points.append(Point(name, "week", "", None, w, Decimal(0)))
    doc, _ = store.tonight(spec, run, points, kind="nightly", first=False)
    assert doc["abstain"] == {"eleven|month": "too_wide", "two|month": "short_history"}
    assert set(doc["selection"]) == {"eleven|month"}  # the one a method was tested on

    def rows(doc: dict) -> dict[str, dict]:
        got = ahead.rows(spec, {"headline": list(history)}, doc, points, today=run)
        assert all(r["grain"] == "week" and r["why"] == ahead.ABSTAIN["short_history"] for r in got)
        return {r["metric"]: r for r in got}

    made = rows(doc)
    for young in ("two", "nine"):
        assert "as more months of data come in" in made[young]["why_more"]["next"]
    assert "why_more" not in made["eleven"]
    # either is enough by itself: the method tested, or the other reason kept for its months
    assert "why_more" not in rows({**doc, "abstain": {}})["eleven"]
    assert "why_more" not in rows({**doc, "selection": {}})["eleven"]


def test_rules_20_short_of_history_is_under_the_count_the_forecast_step_tests_from():
    """The real forecast step, with no known pattern in the way. It tests no method on a number
    with 9 weeks, or with 9 or 15 months: each reads as too little history, and says so. It tests
    one at 10 weeks, at 12 months (against the last value) and at 16 (against the same month last
    year), and none of those reads as too little history."""
    import math

    from othor.engine.forecast import store

    run = dt.date(2026, 12, 14)
    periods = {"w9": 9, "w10": 10, "m9": 9, "m12": 12, "m15": 15, "m16": 16}
    grain = {name: "week" if name.startswith("w") else "month" for name in periods}
    metric = {"status": "active", "kind": "snapshot", "unit": "inr"}
    spec = {
        "metrics": {name: {"name": name, "grain": grain[name], **metric} for name in periods},
        "forecast": {"headline": list(periods), "goals": []},
        "suppressions": [],
    }
    points = []
    for name, n in periods.items():
        for back in range(n if grain[name] == "month" else 0):  # months before November 2026
            m = dt.date(2026 - (back + 1) // 12, (10 - back) % 12 + 1, 1)
            v = 4_000_000 - 30_000 * back + 200_000 * math.sin(back)
            points.append(Point(name, "month", "", None, m, Decimal(round(v))))
        for back in range(n if grain[name] == "week" else 12):  # weeks before the one of 7 Dec
            w = dt.date(2026, 12, 7) - dt.timedelta(weeks=back)
            v = 1_000_000 - 2_000 * back + 50_000 * math.sin(back)
            points.append(Point(name, "week", "", None, w, Decimal(round(v))))
    doc, _ = store.tonight(spec, run, points, kind="nightly", first=False)
    tested = {series.split("|")[0] for series in doc["selection"]}
    assert tested == {"w10", "m12", "m16"}
    for r in ahead.rows(spec, {"headline": list(periods)}, doc, points, today=run):
        short = r.get("why") == ahead.ABSTAIN["short_history"]
        assert short is (r["metric"] not in tested), r["metric"]
        assert not short or "why_more" in r, r["metric"]  # and it says so


def test_rules_20_a_definition_change_says_the_numbers_own_periods():
    """A definition change holds a number back for a few of its own periods: a monthly number
    waits months, where rules 8–19 said "a few weeks" for every number."""
    from othor.briefs import rules

    month = _no_forecast("definition_changed", "dso")
    week = _no_forecast("definition_changed", "metres")
    assert month["why"].endswith("forecasts return in a few months")
    assert "for a few months after the change" in month["why_more"]["means"]
    assert week["why"].endswith("forecasts return in a few weeks")
    assert "for a few weeks after the change" in week["why_more"]["means"]
    with rules.brief_rules("19"):
        old = _no_forecast("definition_changed", "dso")
    assert old["why"] == "Its definition changed recently, so forecasts return in a few weeks"
    assert "why_more" not in old


def test_rules_20_the_repeated_last_value_is_explained_too():
    doc = _doc()
    doc["selection"]["metres|week"] = {
        "method": "naive",
        "baseline": "naive",
        "mae": "1",
        "baseline_mae": "1",
        "periods": 11,
        "calibration": {"k": "1"},
    }
    r = next(
        x for x in ahead.rows(SPEC, VERSION, doc, _points(), today=TODAY) if x["metric"] == "metres"
    )
    assert r["why"] == ahead.ABSTAIN["naive"]
    assert r["why_more"]["means"] == ahead.WHY_MORE["naive"][0].format(periods="weeks")
    assert "stays the same for weeks at a time" in r["why_more"]["means"]


def test_an_issue_made_by_rules_19_keeps_its_reason_alone():
    from othor.briefs import rules

    with rules.brief_rules("19"):
        r = _rows()["gm"]
    assert r["why"] == "Waiting for MIS to update" and "why_more" not in r
    assert ahead.about_why(r) == []
