# SPDX-License-Identifier: Apache-2.0
"""Home's band in dots (owner, 31 Dec 2026): a finding's own chart as a picture of dots."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from othor.charts import dots
from othor.charts.dots import BRIGHT, COLS, FAINT, KINDS, ROWS, render_dots
from othor.charts.spec import KINDS as ALL_KINDS
from othor.charts.spec import Axis, Band, Category, ChartSpec, Series


def _share(*vals: float) -> ChartSpec:
    return ChartSpec(
        id="t",
        kind="bars_share",
        title="Top 4 customers",
        x=Axis("category"),
        categories=tuple(Category(str(k), v, "neutral") for k, v in enumerate(vals)),
        alt_text="Top 4 customers' share.",
    )


def test_the_picture_follows_the_findings_own_figures() -> None:
    def lit(v: float) -> int:
        g = dots.KINDS["bars_share"](_share(v))
        row = min(j for _, j in g)
        return sum(1 for (_i, j), at in g.items() if j == row and at > FAINT)

    assert lit(0.62) == round(0.62 * COLS) and lit(0.42) == round(0.42 * COLS)


def test_a_line_ends_where_its_numbers_end() -> None:
    spec = ChartSpec(
        id="t",
        kind="line",
        title="Orders",
        series=(
            Series(
                "a",
                "Orders",
                "negative",
                (("2026-10-01", 9), ("2026-10-08", 9), ("2026-10-15", 1)),
            ),
        ),
        alt_text="Orders fell.",
    )
    g = KINDS["line"](spec)
    first = min(j for (i, j), at in g.items() if i == 0 and at == BRIGHT)
    last = min(j for (i, j), at in g.items() if i == COLS - 1 and at == BRIGHT)
    assert first == 1 and last == ROWS - 2


def test_a_steep_line_has_no_holes_and_a_range_is_one_even_field() -> None:
    days = ("2026-10-01", "2026-10-08", "2026-10-15")
    spec = ChartSpec(
        id="t",
        kind="line",
        title="Orders",
        series=(Series("a", "Orders", "negative", tuple(zip(days, (5, 5, 30), strict=True))),),
        band=Band(
            "a",
            0.8,
            tuple(zip(days, (3, 3, 3), strict=True)),
            tuple(zip(days, (8, 8, 8), strict=True)),
        ),
        alt_text="Orders jumped.",
    )
    g = KINDS["line"](spec)
    line = {(i, j) for (i, j), at in g.items() if at >= dots.MID}
    for i in range(1, COLS):
        here, was = ([j for a, j in line if a == k] for k in (i, i - 1))
        assert min(abs(a - b) for a in here for b in was) <= 1
    # quiet inside the usual range, bright once it has left it
    assert {at for at in g.values()} == {dots.RANGE, dots.MID, BRIGHT}
    assert g[COLS - 1, 1] == BRIGHT and max(at for (i, _), at in g.items() if i == 0) == dots.MID


def test_the_chart_sits_on_the_bands_own_dots() -> None:
    """The band's dots count from its right edge and its middle (components.css): the chart must
    use the same spacing and stand a whole number of places in, or its dots fall between them."""
    css = Path("othor/web/styles/components.css").read_text()
    half = ROWS * dots.CELL / 2
    assert f"/ {dots.CELL:g}px {dots.CELL:g}px" in css
    assert ROWS % 2 == 0 and f"top calc(50% + {dots.CELL / 2:g}px)" in css
    got = re.search(
        r"weather-dots \{ display: block; position: absolute; right: (\d+)px; top: (.*?);", css
    )
    assert got and int(got[1]) % dots.CELL == 0 and got[2] == f"calc(50% - {half:g}px)"


def test_same_chart_same_bytes_no_words_and_hidden_from_a_screen_reader() -> None:
    svg = render_dots(_share(0.62, 0.42))
    assert svg == render_dots(_share(0.62, 0.42))
    assert 'aria-hidden="true"' in svg and "<text" not in svg and "Top 4" not in svg
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", svg.replace("#wx-dots-ramp", ""))


@pytest.mark.parametrize("kind", sorted(set(ALL_KINDS) - set(KINDS)))
def test_a_kind_with_no_shape_in_dots_draws_nothing(kind: str) -> None:
    spec = _share(0.5)
    object.__setattr__(spec, "kind", kind)
    assert render_dots(spec) == ""


def test_every_kind_the_components_page_shows_draws_small() -> None:
    import inspect

    from othor.web import components_demo

    seen = set()
    for _, f in inspect.getmembers(components_demo, inspect.isfunction):
        if inspect.signature(f).parameters or f.__module__ != components_demo.__name__:
            continue
        got = f()
        for spec in got.values() if isinstance(got, dict) else ():
            if isinstance(spec, ChartSpec) and spec.kind in KINDS:
                svg = render_dots(spec)
                assert svg and len(svg) < 16_000, spec.id
                seen.add(spec.kind)
    assert {"line", "step", "gap_block", "bars_share"} <= seen
