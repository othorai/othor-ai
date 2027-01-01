# SPDX-License-Identifier: Apache-2.0
"""Home's band in dots (owner, 31 Dec 2026): a finding's own chart as a picture of dots."""

from __future__ import annotations

import re

import pytest

from othor.charts import dots
from othor.charts.dots import BRIGHT, COLS, FAINT, KINDS, ROWS, render_dots
from othor.charts.spec import KINDS as ALL_KINDS
from othor.charts.spec import Axis, Category, ChartSpec, Series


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
