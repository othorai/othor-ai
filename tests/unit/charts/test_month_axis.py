# SPDX-License-Identifier: Apache-2.0
"""A forecast's month axis is one even step (#243): the smallest of 1, 2 or 3 months whose
labels fit the width, starting on a quarter month when the step is over one month, so a
year-long chart never reads "Dec Jan Feb Apr Jun Aug Sep Nov". Covers 6, 12 and 18 month
spans at the page and email widths charts are drawn at (PAGE and EMAIL in
othor/engine/sweep_charts.py, ITEM in othor/mail/images.py)."""

from __future__ import annotations

import calendar
import datetime as dt
import itertools
import re

import pytest

from othor.charts.spec import ChartSpec, Period, Series, Unit
from othor.charts.svg import TEXT_W, render_svg

PAGE = (620, 190)
EMAIL = (520, 150)
START = dt.date(2025, 12, 1)  # a December start, as in the issue's example axis
TEXT = re.compile(
    r'<text x="([-\d.]+)" y="([-\d.]+)" font-size="(\d+)" fill="[^"]+" '
    r'text-anchor="(\w+)"[^>]*>([^<]*)</text>'
)
MONTH0 = {f"{dt.date(2026, m, 1):%b}": m - 1 for m in range(1, 13)}


def _spec(n_months: int, start: dt.date = START) -> ChartSpec:
    """Monthly points at each month end (how a forecast's actuals and ahead are stored)."""
    pts = []
    for i in range(n_months):
        y = start.year + (start.month - 1 + i) // 12
        m = (start.month - 1 + i) % 12 + 1
        pts.append((dt.date(y, m, calendar.monthrange(y, m)[1]).isoformat(), 4.5 + (i % 3) * 0.2))
    return ChartSpec(
        id="t",
        kind="line",
        title="t",
        alt_text="t",
        unit=Unit(type="currency", code="INR", scale="cr", decimals=2),
        period=Period("month", pts[0][0], pts[-1][0]),
        series=(Series("m", "Net revenue", "neutral", tuple(pts)),),
    )


def _month_row(svg: str, size: tuple[int, int]) -> list[tuple[str, float, float]]:
    """The month row's labels as (label, box left, box right): the texts on the bottom row."""
    w, h = size
    out = []
    for x_s, y_s, size_s, anchor, s in TEXT.findall(svg):
        if s not in MONTH0 or abs(float(y_s) - (h - 5)) > 0.01:
            continue
        x, width = float(x_s), len(s) * int(size_s) * TEXT_W
        x0 = {"start": x, "middle": x - width / 2, "end": x - width}[anchor]
        out.append((s, x0, x0 + width))
    assert all(x0 >= 0 and x1 <= w for _s, x0, x1 in out), out
    return out


def _indexes(row: list[tuple[str, float, float]], start: dt.date) -> list[int]:
    """Each label's month index (year * 12 + month - 1), unwrapping repeats after a year."""
    out: list[int] = []
    for s, _x0, _x1 in row:
        if not out:
            first = start.year * 12 + start.month - 1
            out.append(first + (MONTH0[s] - first) % 12)
        else:
            step = (MONTH0[s] - out[-1]) % 12 or 12
            out.append(out[-1] + step)
    return out


@pytest.mark.parametrize("n_months", [6, 12, 18])
@pytest.mark.parametrize("size", [PAGE, EMAIL])
def test_month_ticks_are_evenly_spaced_and_never_overlap(
    n_months: int, size: tuple[int, int]
) -> None:
    row = _month_row(render_svg(_spec(n_months), size), size)
    idx = _indexes(row, START)
    assert len(row) > 1, row
    steps = {b - a for a, b in itertools.pairwise(idx)}
    assert len(steps) == 1, [s for s, *_ in row]  # one even step, never a greedy skip
    step = steps.pop()
    assert step in (1, 2, 3), [s for s, *_ in row]
    for (_s, _x0, x1), (_s2, x0_next, _x1_next) in itertools.pairwise(row):
        assert x0_next >= x1, row  # no two month labels overlap
    first = START.year * 12 + START.month - 1
    if step == 1:
        assert idx[0] == first and idx[-1] == first + n_months - 1  # every month labelled
    else:
        assert idx[0] % 3 == 0, [s for s, *_ in row]  # starts on a quarter month


def test_a_narrow_chart_steps_by_threes_on_quarters() -> None:
    """At a narrow width 18 months takes the 3-month step, and every tick is a quarter."""
    row = _month_row(render_svg(_spec(18), (300, 130)), (300, 130))
    assert [s for s, *_ in row] == ["Jan", "Apr", "Jul", "Oct", "Jan", "Apr"]
    assert all(i % 3 == 0 for i in _indexes(row, START))


def test_a_stepped_axis_starts_on_the_first_quarter_in_the_span() -> None:
    """A span starting in February steps from April (the first quarter), not from February."""
    start = dt.date(2026, 2, 1)
    row = _month_row(render_svg(_spec(18, start), EMAIL), EMAIL)
    idx = _indexes(row, start)
    assert {b - a for a, b in itertools.pairwise(idx)} == {2}
    assert row[0][0] == "Apr" and idx[0] % 3 == 0
