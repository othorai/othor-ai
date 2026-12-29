# SPDX-License-Identifier: Apache-2.0
"""0.43.5 (the 100-night run of 2 Dec): a value written on a chart carries its series' unit, in
the chart's own scale, as the app's one formatter writes it. Before, a ₹ lakh chart's lowest
point read "42.70", a freight-per-metre chart's "12.50" and "per unit, each week · 7.06" beside
"₹4.46", a metres chart's "73,284", and What's ahead drew metres as "Actual · 1.8 L" on an axis
of "0.5 L / 1.0 L / 1.5 L" beside a card of "1,00,034 m"."""

from __future__ import annotations

import datetime as dt
import re

from othor.charts.spec import ChartSpec, Period, Series, Unit
from othor.charts.svg import render_svg

D0 = dt.date(2026, 7, 6)
LABEL = re.compile(r'<text [^>]*font-weight="500">([^<]*)</text>')


def _chart(unit: Unit, vals: list[float], name: str = "Actual") -> str:
    pts = tuple(((D0 + dt.timedelta(weeks=i)).isoformat(), v) for i, v in enumerate(vals))
    spec = ChartSpec(
        id="t",
        kind="line",
        title="t",
        alt_text="t",
        unit=unit,
        period=Period("week", pts[0][0], pts[-1][0]),
        series=(Series("a", name, "neutral", pts),),
    )
    return render_svg(spec, (620, 190))


def _labels(svg: str) -> list[str]:
    return LABEL.findall(svg)


def test_a_lakh_chart_says_its_values_in_lakh_with_the_rupee():
    said = _labels(_chart(Unit("currency", "INR", "l", 2), [60.0, 42.7, 85.8, 70.0]))
    assert "₹85.8 L" in said and "₹42.7 L" in said
    assert "Actual · ₹70 L" in said
    assert not any(re.fullmatch(r"[\d.,]+", s) for s in said), said


def test_a_crore_chart_says_crore():
    svg = _chart(Unit("currency", "INR", "cr", 2), [4.5, 5.23, 4.0, 4.46])
    assert "₹5.23 Cr" in _labels(svg) and "· ₹4.46 Cr</title>" in svg


def test_a_small_rupee_chart_says_rupees():
    said = _labels(
        _chart(Unit("currency", "INR", "none", 2), [4.1, 12.5, 2.46, 7.06], "per unit, each week")
    )
    # #458 (0.61.1): the values on the line are one group, three figures of the largest
    assert "per unit, each week · ₹7.1" in said
    assert "₹12.5" in said and "₹2.5" in said


def test_a_metres_chart_says_metres():
    svg = _chart(Unit("metres", decimals=0), [92_000.0, 73_284.0, 1_62_250.0, 1_00_034.0])
    said = _labels(svg)
    assert "73,284 m" in said and "Actual · 1,00,034 m" in said
    # 0.52: every tick carries its unit ("50,000 m"), so the axis no longer names it apart
    assert re.search(r">[\d,]+ m</text>", svg)
    assert " L<" not in svg


def test_hover_carries_the_unit_too():
    svg = _chart(Unit("currency", "INR", "none", 2), [4.1, 5.4])
    assert "· ₹5.4</title>" in svg
    svg = _chart(Unit("metres", decimals=0), [92_000.0, 1_00_034.0])
    assert "· 1,00,034 m</title>" in svg


def test_a_rate_in_rupees_charts_as_rupees():
    from othor.briefs import values

    u = values.chart_unit("inr_per_metre")
    assert u.type == "currency" and u.scale == "none"
    assert "Actual · ₹41.4" in _labels(_chart(u, [38.5, 45.1, 41.4]))
