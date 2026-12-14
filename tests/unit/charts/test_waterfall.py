# SPDX-License-Identifier: Apache-2.0
"""The waterfall (M15.3, the Test tab): a total, each part's move from the running level, the
next total; drawn from the ChartSpec alone."""

from __future__ import annotations

import re

from othor.charts.spec import Axis, Category, ChartSpec, Unit
from othor.charts.svg import render_svg


def _spec() -> ChartSpec:
    cats = (
        Category("Sep total", 8.84, "neutral", total=True),
        Category("West", 1.20, "positive"),
        Category("South", -1.40, "negative"),
        Category("Oct total", 8.64, "neutral", total=True),
    )
    return ChartSpec(
        id="test:x",
        kind="waterfall",
        title="How the total moved",
        unit=Unit("currency", "INR", "cr", 2),
        x=Axis("category"),
        categories=cats,
        alt_text="x",
    )


def test_the_parts_lead_from_one_total_to_the_next():
    c = _spec().categories
    assert round(c[0].value + sum(x.value for x in c[1:-1]), 2) == c[-1].value


def test_it_draws_a_bar_per_category_with_its_value():
    svg = render_svg(_spec(), (620, 220))
    assert svg.count("<rect") >= 4
    # 0.52: the bars are one group, each with its unit (#317 d: never a bare "−1.40")
    for text in ("Sep total", "West", "South", "Oct total", "+₹1.20 Cr", "−₹1.40 Cr", "₹8.84 Cr"):
        assert text in svg, text
    assert "₹8.64 Cr" in svg
    # the axis starts above zero so the totals keep their height, and says so
    assert re.search(r"axis from ", svg)


def test_a_waterfall_with_nothing_to_draw_is_an_empty_chart_not_an_error():
    """1 Dec 2026, indigodemo: a Look back bridge of a per-metre figure in ₹ crore had every value
    round to 0.0; the page failed (min() of no levels). Now the chart is drawn empty."""
    cats = (
        Category("FY25 total", 0.0, "neutral", total=True),
        Category("Coimbatore", 0.0, "positive"),
        Category("Surat", 0.0, "negative"),
        Category("FY26 total", 0.0, "neutral", total=True),
    )
    spec = ChartSpec(
        id="test:zero",
        kind="waterfall",
        title="How the total moved",
        unit=Unit("currency", "INR", "cr", 2),
        x=Axis("category"),
        categories=cats,
        alt_text="x",
    )
    svg = render_svg(spec, (500, 240))
    assert svg.startswith("<svg") and "</svg>" in svg
