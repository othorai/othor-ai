# SPDX-License-Identifier: Apache-2.0
"""The demo review of 21 Dec 2026 (figure style 21): a widening spread's verb follows the middle
80% the line shows, and the line shows both ends; a headline tile's change against last week
names the known pattern either week falls in; a Home card draws its headline finding's own
chart, never the next finding's. A run sealed before keeps its words."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from othor.briefs import tiles
from othor.briefs.values import figure_style
from othor.engine import sweep_text
from othor.web.brief_view import lead_chart_raw
from tests.unit.briefs.test_tiles import RUN, SPEC, _months

FIX = json.loads(
    (Path(__file__).parents[1] / "engine" / "fixtures" / "findings_1nov.json").read_text()
)
BY = {(f["detector"], f["breakdown_value"]): f for f in FIX["findings"]}

# the frozen demo's 1 Nov night: the spread measure ×3.7, the middle 80% about ×2
DEMO = {
    "unit": "days",
    "mean_prior": "4.122723",
    "mean_recent": "4.292975",
    "p10_prior": "3.668574",
    "p10_recent": "3.194950",
    "p90_prior": "4.511132",
    "p90_recent": "4.928322",
    "sd_prior": "0.332686",
    "sd_recent": "1.238298",
    "started": "2026-09-14",
}


def _spread() -> dict:
    f = {**BY[("rising_variance", "Coimbatore")]}
    f["slots"] = {**f["slots"], **DEMO}
    return f


def test_the_spread_verb_follows_the_middle_80_and_the_line_shows_both_ends() -> None:
    w = sweep_text.words(_spread(), FIX["spec"])
    assert " doubled from " in w["title"] and "tripled" not in w["title"]
    assert w["line"] == (
        "The middle 80% now take 3.2 days to 4.9 days, against 3.7 days to 4.5 days before."
    )


def test_a_night_sealed_before_style_21_keeps_its_spread_words() -> None:
    with figure_style("20"):
        w = sweep_text.words(_spread(), FIX["spec"])
    assert " tripled from " in w["title"]
    assert w["line"] == "The slowest tenth now take 4.9 days, up from 4.5 days."


def _weeks(metric: str, values: list[float], start: dt.date) -> list:
    from decimal import Decimal

    from othor.engine.store import Point

    return [
        Point(metric, "week", "", None, start + dt.timedelta(weeks=i), Decimal(str(v)))
        for i, v in enumerate(values)
    ]


def test_a_tile_change_names_the_known_pattern_its_week_falls_in() -> None:
    spec = {
        "metrics": {
            "metres": {
                "name": "Metres dispatched",
                "unit": "metres",
                "grain": "week",
                "kind": "flow",
            }
        }
    }
    pts = _weeks("metres", [90000, 95000, 36735, 175436], dt.date(2026, 9, 28))
    diwali = [(dt.date(2026, 10, 19), dt.date(2026, 10, 25), "Diwali week", ["metres"])]
    t = tiles.tile(spec, "metres", pts, [], [], RUN, known=diwali)
    assert t["comparison"]["text"] == "+378% vs week of 12 Oct · Diwali week"
    with figure_style("20"):
        old = tiles.tile(spec, "metres", pts, [], [], RUN, known=diwali)
    assert old["comparison"]["text"] == "+378% vs week of 12 Oct"
    plain = tiles.tile(spec, "metres", pts, [], [], RUN, known=[])
    assert plain["comparison"]["text"] == "+378% vs week of 12 Oct"


def test_a_month_tile_outside_any_pattern_is_unchanged() -> None:
    up = _months("dso", [50] * 11 + [52])
    t = tiles.tile(SPEC, "dso", up, [], [], RUN, known=[])
    assert t["comparison"]["text"] == "+4% vs Sep"


def test_a_card_never_draws_the_next_findings_chart_under_its_headline() -> None:
    a_chart = json.dumps({"id": "x"})
    body = {
        "items": [
            {"title": "14 customers quiet", "chart": None},
            {"title": "Top 4", "chart": a_chart},
        ],
        "tiles": [],
    }
    assert lead_chart_raw(body) is None


def test_469_the_builders_no_chart_note_is_never_shown() -> None:
    from othor.web.templating import templates

    mod = templates.env.get_template("components/sweep.html").make_module({})
    rows = {
        "headers": ["Account", "Last 12 m"],
        "rows": [["A", "₹1 L"]],
        "note": "No chart by design: these accounts produce no rows.",
        "more": 12,
        "noun": "accounts",
        "total": 13,
    }
    html = str(mod.rows_table(rows))
    assert "No chart by design" not in html
    assert "12 more in the finding." in html


def test_467_a_range_part_reads_after_its_number() -> None:
    f = {"breakdown_value": "Over 90 days", "breakdown": "age"}
    assert sweep_text.part(f, {}) == " over 90 days"
    assert sweep_text.part({**f, "breakdown_value": "0–30 days"}, {}) == " for 0–30 days"
    assert sweep_text.part({**f, "breakdown_value": "South"}, {}) == " in South"
    with figure_style("20"):
        assert sweep_text.part(f, {}) == " in Over 90 days"


def test_472_a_pair_chart_says_per_metre_as_its_words_do() -> None:
    from othor.engine import finding_charts as fc
    from tests.unit.engine.test_pair_chart_v2 import SPEC as PAIR
    from tests.unit.engine.test_pair_chart_v2 import _finding, _series

    spec = {
        "metrics": {**PAIR["metrics"], "metres": {"name": "Metres dispatched", "unit": "metres"}}
    }
    for version in ("1", "2"):
        c = fc._pair(_finding(version), _series(), spec)
        assert c is not None
        labels = [c.title, c.alt_text, *(s.name for s in c.series)]
        assert not any("per unit" in str(x) for x in labels), labels
        assert any("per metre" in str(x) for x in labels)
        with figure_style("20"):
            old = fc._pair(_finding(version), _series(), spec)
        assert old is not None and "per unit" in old.title + " ".join(s.name for s in old.series)


def test_470_a_tile_chart_in_words_never_reads_as_a_total() -> None:
    pts = _months("net_revenue", [46_200_000] * 12)
    t = tiles.tile(SPEC, "net_revenue", pts, [], [], RUN)
    alt = json.loads(t["chart"])["alt_text"] if isinstance(t["chart"], str) else t["chart"].alt_text
    assert alt.startswith("Net revenue each month, 12 months to Oct; Oct: ₹4.62 Cr")
    with figure_style("20"):
        old = tiles.tile(SPEC, "net_revenue", pts, [], [], RUN)
    oalt = (
        json.loads(old["chart"])["alt_text"]
        if isinstance(old["chart"], str)
        else old["chart"].alt_text
    )
    assert oalt.startswith("Net revenue, last 12 months to Oct: ₹4.62 Cr")


def test_470_a_daily_number_read_on_some_days_says_readings() -> None:
    s = [(dt.date(2026, 8, 23) + dt.timedelta(weeks=i), 1) for i in range(12)]
    assert tiles.chart_said("Receivables over 60 days", "day", s, "₹98.9 L") == (
        "Receivables over 60 days, 12 readings from 23 Aug to 8 Nov; 8 Nov: ₹98.9 L"
    )


def test_473_a_direction_verb_takes_the_figure_without_its_sign() -> None:
    from othor.ai.slots import Slots

    s = Slots(values={"{n1}": "+6.7%", "{n2}": "−₹2 L", "{n3}": "+4"})
    assert s.fill("FY26 revenue rose {n1}.")[0] == "FY26 revenue rose 6.7%."
    assert s.fill("Costs fell by {n2}; the change was {n3}.")[0] == (
        "Costs fell by ₹2 L; the change was +4."
    )


def test_473_the_allowance_is_the_plans_only_when_the_plan_sets_it(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from types import SimpleNamespace as NS

    from othor.ai import usage
    from othor.web.routes import pages

    monkeypatch.setattr(usage, "used_this_month", lambda *a: 0)
    svc = NS(
        settings=NS(billing="on", ai_monthly_tokens=500_000),
        clock=lambda: dt.datetime(2026, 12, 21, 6),
    )
    tz = dt.UTC
    ent = NS(plan="enterprise", plan_numbers=0, plan_until=None, ai_cap_tokens=None)
    growth = NS(plan="growth", plan_numbers=50, plan_until=None, ai_cap_tokens=None)
    assert pages._ai_cap(None, svc, ent, tz)["from_plan"] is False
    assert pages._ai_cap(None, svc, growth, tz)["from_plan"] is True
