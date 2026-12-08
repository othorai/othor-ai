# SPDX-License-Identifier: Apache-2.0
"""#168 (0.41): a broken relationship of version 2 says its change total over total ("Freight
expense per metre is up 8%"); its chart draws that same number, freight per metre, with the level
before the break and since, so the picture can't contradict the words. A version 1 finding keeps
its indexed chart (runs made by version 1 replay as made)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.charts.svg import render_svg
from othor.engine import finding_charts as fc
from othor.engine.detectors.base import SeriesIndex
from othor.engine.store import Point

SPEC = {
    "metrics": {
        "freight": {"name": "Freight expense", "unit": "inr"},
        "metres": {"name": "Metres dispatched", "unit": "count"},
    }
}
START = dt.date(2026, 6, 1)
BREAK = START + dt.timedelta(weeks=14)


def _series() -> SeriesIndex:
    pts = []
    for w in range(20):
        day = START + dt.timedelta(weeks=w)
        metres = Decimal(1000 + 300 * (w % 3))
        rate = Decimal("5.4") if day >= BREAK else Decimal("5.0")
        pts += [
            Point("metres", "week", "", None, day, metres),
            Point("freight", "week", "", None, day, metres * rate),
        ]
    return SeriesIndex(pts)


def _finding(version: str) -> dict:
    return {
        "fingerprint": "pair-v2",
        "detector": "broken_relationship",
        "version": version,
        "entities": ["freight", "metres"],
        "slots": {
            "break": BREAK.isoformat(),
            "r_before": "0.81",
            "r_after": "0.02",
            "ratio_before": "5.0",
            "ratio_after": "5.4",
            "ratio_change": "0.08",
        },
    }


def test_version_2_draws_the_number_its_words_state():
    chart = fc.load(fc.build(_finding("2"), _series(), SPEC))
    (line,) = chart.series
    assert line.role == "muted" and "per unit" in line.name
    assert {round(v, 2) for _, v in line.points} == {5.0, 5.4}  # freight per metre, not an index
    levels = [a for a in chart.annotations if a.type == "level"]
    assert [round(a.value, 2) for a in levels] == [5.0, 5.4]
    assert levels[0].label == "₹5.00 before" and levels[1].label == "₹5.40 since · +8%"
    assert levels[1].role == "negative" and "index" not in chart.title
    svg = render_svg(chart, (640, 240))
    assert "+8%" in svg and "₹5.40 since" in svg


def test_version_1_keeps_its_indexed_chart():
    chart = fc.load(fc.build(_finding("1"), _series(), SPEC))
    assert chart.title.endswith("· index") and len(chart.series) == 2


def test_0435_words_and_chart_name_one_date():
    """0.43.5 (the 100-night run of 2 Dec, nights 094–101): an open item said "decoupled on 7 Sep"
    and asked about "the week of 7 Sep" (the date it opened with), while its chart's band read
    "from 14 Sep" (tonight's break, a week later). The date the words say drives the chart."""
    from othor.engine.sweep_text import words

    opened = BREAK - dt.timedelta(weeks=1)
    f = _finding("5")
    f["slots"] |= {
        "from": BREAK.isoformat(),
        "since": opened.isoformat(),
        "weeks_together": 20,
        "weeks_before": 20,
        "weeks_after": 6,
        "money_per_month": "150000",
    }
    f |= {"metric": "freight"}
    w = words(f, SPEC)
    said = f"{opened.day} {opened:%b}"
    assert w["title"].endswith(f"decoupled on {said}") and w["question"]["text"].endswith(
        f"{said}?"
    )
    chart = fc.load(fc.build(f, _series(), SPEC))
    (region,) = [a for a in chart.annotations if a.type == "region"]
    assert region.from_ == opened.isoformat() and region.label.startswith(f"from {said} ·")
    after = [a for a in chart.annotations if a.type == "level"][1]
    assert after.from_ == opened.isoformat()
    assert f"before {said}" in chart.alt_text
    tonight = f"{BREAK.day} {BREAK:%b}"
    assert f"from {tonight}" not in render_svg(chart, (640, 240)) and tonight not in chart.alt_text


def test_0435_a_version_4_chart_replays_at_tonights_break():
    f = _finding("4")
    f["slots"] |= {"from": BREAK.isoformat(), "since": "2026-08-31", "weeks_together": 33}
    (region,) = [a for a in fc.load(fc.build(f, _series(), SPEC)).annotations if a.type == "region"]
    assert region.from_ == BREAK.isoformat()
