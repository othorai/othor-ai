# SPDX-License-Identifier: Apache-2.0
"""The spec pieces prototyped for the Sweep charts preview (docs/plans/sweep-charts.md): written
only when set, so every stored chart keeps its bytes; they round-trip and draw deterministically."""

from __future__ import annotations

import pytest

from othor.charts.spec import (
    Annotation,
    Axis,
    Band,
    Category,
    ChartSpec,
    Series,
    SpecError,
    Unit,
    YAxis,
)
from othor.charts.svg import render_svg

PTS = (("2026-08-03", 1.0), ("2026-08-10", 2.0), ("2026-08-17", 1.5))


def test_new_fields_are_left_out_when_unset() -> None:
    c = ChartSpec(
        id="x",
        kind="line",
        title="x",
        alt_text="x",
        series=(Series("a", "a", "neutral", PTS),),
        band=Band("a", 0.8, PTS, PTS),
    )
    d = c.to_dict()
    assert not {"scale", "shift", "unit"} & set(d["series"][0])
    assert "caption" not in d["y"] and "emphasis" not in d["band"]


def test_new_fields_round_trip() -> None:
    c = ChartSpec(
        id="x",
        kind="line",
        title="x",
        alt_text="x",
        y=YAxis(caption=True),
        series=(
            Series("a", "a", "neutral", PTS, scale="own", unit=Unit("count")),
            Series("b", "b", "positive", PTS, scale="own", shift=2),
        ),
        band=Band("a", 0.8, PTS, PTS, emphasis=True),
        annotations=(Annotation("level", from_=PTS[0][0], to=PTS[-1][0], value=1.5, role="good"),),
    )
    again = ChartSpec.from_json(c.to_json())
    assert again == c and again.to_json() == c.to_json()
    assert render_svg(c, (340, 160)) == render_svg(again, (340, 160))


def test_columns_draw_and_check_their_keys() -> None:
    c = ChartSpec(
        id="x",
        kind="columns",
        title="x",
        alt_text="lead bars",
        x=Axis("category", label="weeks first"),
        y=YAxis(zero_line=True),
        categories=(
            Category("1", -0.3, "muted"),
            Category("2", 0.9, "positive", label="strongest"),
            Category("3", 0.0, "muted"),
        ),
        annotations=(Annotation("point", at="2"), Annotation("vline", at="3", value=0.5)),
    )
    a, b = render_svg(c, (340, 140)), render_svg(c, (340, 140))
    assert a == b and "strongest" in a and "lead bars" in a
    with pytest.raises(SpecError, match="key"):
        ChartSpec(
            id="x",
            kind="columns",
            title="x",
            alt_text="x",
            categories=(Category("1", 1.0, "muted"),),
            series=(Series("s", "s", "muted", (("2", 1.0),)),),
        )


def test_a_level_needs_a_line_or_step() -> None:
    with pytest.raises(SpecError, match="level"):
        ChartSpec(
            id="x",
            kind="bars_share",
            title="x",
            alt_text="x",
            categories=(Category("a", 0.5, "neutral"),),
            annotations=(Annotation("level", from_="2026-01-01", to="2026-02-01", value=1.0),),
        )
