# SPDX-License-Identifier: Apache-2.0
"""Chart labels don't collide (M12, the 9c deferrals in docs/ui-review/gaps.md): at the sizes
9c and the brief use, no two text labels overlap, no label sits on an annotated point, whole-number
ticks print without decimals ("4 d", not "4.0 d"), and the "no invoices" box fits its label."""

from __future__ import annotations

import itertools
import re

import pytest

from othor.charts.svg import TEXT_W, render_svg
from othor.web.components_demo import demo_specs

SPECS = demo_specs()
SIZES = {
    "bars_contribution": (380, 96),
    "step": (400, 104),
    "bars_share": (300, 84),
    "gap_block": (400, 96),
    "line_spread": (400, 100),
    "line_decoupling": (400, 110),
    "line_forecast": (400, 100),
}
TEXT = re.compile(
    r'<text x="([-\d.]+)" y="([-\d.]+)" font-size="(\d+)" fill="[^"]+" '
    r'text-anchor="(\w+)"[^>]*>([^<]*)</text>'
)


def boxes(svg: str) -> list[tuple[str, float, float, float, float]]:
    out = []
    for x, y, size, anchor, s in TEXT.findall(svg):
        x, y, size = float(x), float(y), int(size)
        w = len(s) * size * TEXT_W
        x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
        out.append((s, x0, y - size * 0.8, x0 + w, y + size * 0.2))
    return out


def overlaps(a: tuple, b: tuple) -> bool:  # type: ignore[type-arg]
    return a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]


@pytest.mark.parametrize("name", sorted(SIZES))
def test_no_two_labels_overlap(name: str) -> None:
    bx = boxes(render_svg(SPECS[name], SIZES[name]))
    bad = [(a[0], b[0]) for i, a in enumerate(bx) for b in bx[i + 1 :] if overlaps(a, b)]
    assert bad == []


@pytest.mark.parametrize("name", sorted(SIZES))
def test_labels_stay_inside_the_chart(name: str) -> None:
    w, h = SIZES[name]
    for s, x0, y0, x1, y1 in boxes(render_svg(SPECS[name], SIZES[name])):
        assert x0 >= -1 and x1 <= w + 1 and y0 >= -1 and y1 <= h + 1, (s, x0, y0, x1, y1)


def test_no_label_on_the_breach_point() -> None:
    svg = render_svg(SPECS["line_forecast"], SIZES["line_forecast"])
    (cx, cy) = map(float, re.search(r'<circle cx="([-\d.]+)" cy="([-\d.]+)" r="3.5"', svg).groups())  # type: ignore[union-attr]
    dot = ("•", cx - 4, cy - 4, cx + 4, cy + 4)
    assert [b[0] for b in boxes(svg) if overlaps(b, dot)] == []


def test_whole_number_ticks_have_no_decimals() -> None:
    svg = render_svg(SPECS["line_spread"], SIZES["line_spread"])
    ticks = [b[0] for b in boxes(svg) if b[0].endswith(" d") and not b[0].startswith("average")]
    assert ticks and all(".0 d" not in t for t in ticks), ticks


def test_the_gap_box_fits_its_label() -> None:
    svg = render_svg(SPECS["gap_block"], SIZES["gap_block"])
    rect = re.search(
        r'<rect x="([-\d.]+)" y="[-\d.]+" width="([-\d.]+)" height="[-\d.]+" fill="none"', svg
    )
    assert rect
    x, w = float(rect.group(1)), float(rect.group(2))
    (label,) = [b for b in boxes(svg) if b[0] == "no invoices"]
    assert label[1] >= x + 2 and label[3] <= x + w - 2


@pytest.mark.parametrize("name", ["line_spread", "line_decoupling", "line_forecast", "step"])
def test_no_label_sits_on_a_data_line(name: str) -> None:
    svg = render_svg(SPECS[name], SIZES[name])
    pts = []
    for poly in re.findall(r'<polyline points="([^"]+)"', svg):
        xy = [tuple(map(float, p.split(","))) for p in poly.split()]
        for (x0, y0), (x1, y1) in itertools.pairwise(xy):
            pts += [(x0 + (x1 - x0) * i / 10, y0 + (y1 - y0) * i / 10) for i in range(11)]
    # smooth lines (v0.25): sample each cubic segment of the drawn path
    for d in re.findall(r'<path d="(M [^"]+)" fill="none"', svg):
        nums = [float(n) for n in re.findall(r"-?[\d.]+", d)]
        x, y = nums[0], nums[1]
        rest = nums[2:]
        for k in range(0, len(rest) - 5, 6):
            c1x, c1y, c2x, c2y, x1, y1 = rest[k : k + 6]
            for i in range(11):
                u = i / 10
                a, b, c, e = (1 - u) ** 3, 3 * (1 - u) ** 2 * u, 3 * (1 - u) * u**2, u**3
                pts.append((a * x + b * c1x + c * c2x + e * x1, a * y + b * c1y + c * c2y + e * y1))
            x, y = x1, y1
    bad = {
        b[0]
        for b in boxes(svg)
        for x, y in pts
        if b[1] + 1 < x < b[3] - 1 and b[2] + 1 < y < b[4] - 1
    }
    assert bad == set()


def test_the_last_month_at_the_right_edge_stays_inside() -> None:
    """6a2 (M12b): twelve months to the right edge; "Oct" was cut to "O"."""
    import datetime as dt

    from othor.charts.spec import ChartSpec, Period, Series, Unit

    months = [dt.date(2025 + (10 + i) // 12, (10 + i) % 12 + 1, 1) for i in range(12)]
    pts = tuple((d.isoformat(), 4.5 + (i % 3) * 0.2) for i, d in enumerate(months))
    spec = ChartSpec(
        id="t",
        kind="line",
        title="t",
        unit=Unit("currency", "INR", "cr", 2),
        period=Period("month", pts[0][0], pts[-1][0]),
        series=(Series("m", "Net revenue", "neutral", pts),),
        alt_text="t",
    )
    w, h = 600, 160
    labels = boxes(render_svg(spec, (w, h)))
    assert any(s == "Oct" for s, *_ in labels)
    for s, x0, _y0, x1, _y1 in labels:
        assert x0 >= -1 and x1 <= w + 1, (s, x0, x1)


def _spread_chart() -> object:
    """The widening spread of nights 055–098 (#336): 4.2–4.3 days a day at Coimbatore, the spread
    widening from 7 Sep, the night of 19 Sep; built by the finding chart's own code."""
    import datetime as dt
    import types

    from othor.engine import finding_charts

    start, end = dt.date(2026, 5, 20), dt.date(2026, 9, 18)
    days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
    vals = [
        4.2 + 0.9 * ((i * 7) % 5 - 2) / 2 * (2 if d >= dt.date(2026, 9, 7) else 1) / 3
        for i, d in enumerate(days)
    ]
    series = types.SimpleNamespace(get=lambda *a: types.SimpleNamespace(periods=days, values=vals))
    f = {
        "fingerprint": "spread1",
        "metric": "dispatch_time",
        "breakdown": "plant",
        "breakdown_value": "Coimbatore",
        "window": ["2026-05-20", "2026-09-18"],
        "slots": {"started": "2026-09-07", "mean_recent": "4.3"},
    }
    spec = {"metrics": {"dispatch_time": {"name": "Dispatch time", "unit": "days"}}}
    return finding_charts._variance(f, series, spec)


def test_a_spread_charts_line_says_one_average() -> None:
    """#336: the line's label read 'average 4.3 d · 4.1 d' (its name held the finding's average,
    its end the chart's last). From figure style 15 the name is "average" and the end its own
    figure; a run sealed before keeps its name."""
    from othor.briefs import values

    chart = _spread_chart()
    assert chart.series[0].name == "average"
    svg = render_svg(chart, (560, 200))
    said = [s for s, *_ in boxes(svg) if s.startswith("average")]
    assert len(said) == 1 and said[0].count(" d") <= 1, said
    with values.figure_style("14"):
        assert _spread_chart().series[0].name == "average 4.3 d"


@pytest.mark.parametrize("size", [(560, 200), (560, 120), (400, 160)])
def test_no_label_is_written_across_a_marker_line(size: tuple[int, int]) -> None:
    """#336: the 'spread starts widening' line ran through 'middle 80%' and the line's name;
    its own label straddled it near the chart's right edge."""
    chart = _spread_chart()
    svg = render_svg(chart, size)
    m = re.search(r'<line x1="([\d.]+)" x2="\1" y1="10"', svg)
    assert m, "no marker line"
    x = float(m.group(1))
    top, bottom = 10, size[1] - 20  # the line's ends; the month row sits under it
    crossing = [s for s, x0, y0, x1, y1 in boxes(svg) if x0 < x < x1 and y0 < bottom and y1 > top]
    assert crossing == []
