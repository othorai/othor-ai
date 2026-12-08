# SPDX-License-Identifier: Apache-2.0
"""0.29 (Discover 2.0): the dashboard's chart kinds. Each round-trips through JSON, draws only
what its spec carries, and uses role colours (no green for data)."""

from __future__ import annotations

import re

import pytest

from othor.charts.png import render_png
from othor.charts.spec import ChartSpec
from othor.charts.svg import ROLE, render_svg
from othor.web.components_demo import demo_specs

NEW = ("stacked_share", "heatmap", "bullet", "small_multiples", "line_ahead")
S = demo_specs()


@pytest.mark.parametrize("name", NEW)
def test_round_trip_and_png(name: str) -> None:
    spec = S[name]
    again = ChartSpec.from_json(spec.to_json())
    assert render_svg(again) == render_svg(spec)
    assert render_png(spec)[:4] == b"\x89PNG"


def test_stacked_share_fills_each_bar_to_the_top() -> None:
    svg = render_svg(S["stacked_share"], (520, 200))
    heights = [float(h) for h in re.findall(r'<rect [^>]*height="([\d.]+)"', svg)]
    per_bar = len(S["stacked_share"].series)
    bars = [sum(heights[i : i + per_bar]) for i in range(0, len(heights), per_bar)]
    assert all(abs(b - (200 - 18 - 20)) < 0.1 for b in bars)
    assert ">29%<" in svg


def test_heatmap_draws_one_cell_per_value() -> None:
    svg = render_svg(S["heatmap"], (520, 160))
    cells = sum(len(s.points) for s in S["heatmap"].series)
    assert svg.count('rx="4"') == cells
    assert ">Fri<" in svg


def test_bullet_tints_the_bad_side_of_the_goal() -> None:
    svg = render_svg(S["bullet"], (300, 50))
    assert ">goal 45<" in svg and ">44<" in svg
    assert f'fill="{ROLE["negative"]}" fill-opacity="0.14"' in svg


def test_small_multiples_colour_only_the_one_to_look_at() -> None:
    svg = render_svg(S["small_multiples"], (300, 190))
    assert svg.count(f'stroke="{ROLE["negative"]}"') == 1
    assert svg.count(f'stroke="{ROLE["muted"]}"') == 2


def test_the_forecast_band_reaches_past_the_last_actual() -> None:
    svg = render_svg(S["line_ahead"], (760, 260))
    assert ">Jan<" in svg  # the axis runs to the band's end, three months ahead


# Forecasts 1.0 (F3): the line's horizon option ------------------------------------------------


def test_horizon_round_trips_and_draws_png() -> None:
    spec = S["line_horizon"]
    again = ChartSpec.from_json(spec.to_json())
    assert again == spec and render_svg(again) == render_svg(spec)
    assert render_png(spec)[:4] == b"\x89PNG"


def test_horizon_marks_where_it_can_see_and_runs_the_axis_to_its_end() -> None:
    svg = render_svg(S["line_horizon"], (760, 260))
    assert ">can see to here · Nov<" in svg and ">today<" in svg
    assert ">Mar<" in svg  # the axis runs past the band to the horizon's end (the year end)
    assert ">Assumption<" in svg  # the zone past the stored periods, shaded and named
    # the range past where it can see is drawn lighter than the likely range before it
    fills = re.findall(rf'fill="{ROLE["positive"]}" fill-opacity="([\d.]+)"', svg)
    assert fills[:2] == ["0.22", "0.1"]


def test_horizon_needs_its_date() -> None:
    from othor.charts.spec import Annotation, SpecError

    with pytest.raises(SpecError):
        ChartSpec(
            id="x",
            kind="line",
            title="x",
            alt_text="x",
            annotations=(Annotation("horizon", label="can see to here"),),
        )


def test_a_line_without_a_horizon_is_drawn_as_before() -> None:
    import dataclasses

    plain = dataclasses.replace(
        S["line_horizon"],
        annotations=tuple(a for a in S["line_horizon"].annotations if a.type != "horizon"),
    )
    svg = render_svg(plain, (760, 260))
    assert "can see to here" not in svg
    assert re.findall(rf'fill="{ROLE["positive"]}" fill-opacity="([\d.]+)"', svg)[:1] == ["0.22"]


# #219 (30 Nov 2026): a label at the chart's edge stays inside it ------------------------------


def _text_boxes(svg: str) -> list[tuple[str, float, float]]:
    """Each label's text and its estimated left and right edges (the placement's own width)."""
    from othor.charts.svg import TEXT_W

    out = []
    for m in re.finditer(
        r'<text x="([\d.-]+)" y="[\d.-]+" font-size="(\d+)"[^>]*text-anchor="(\w+)"'
        r'[^>]*font-weight="(\d+)">([^<]*)</text>',
        svg,
    ):
        x, size, anchor, weight, s = float(m[1]), int(m[2]), m[3], int(m[4]), m[5]
        w = len(s) * size * TEXT_W * (1.1 if weight >= 600 else 1.0)
        x0 = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
        out.append((s, x0, x0 + w))
    return out


def _range(kind: str, goal: float, label: str):
    from othor.charts.spec import Annotation, Category

    return ChartSpec(
        id=f"t:{kind}",
        kind=kind,
        title="Net revenue",
        alt_text="Net revenue",
        categories=(
            Category("low", 520.0, "positive", label="$520M"),
            Category("high", 570.0, "positive", label="$570M"),
            Category("expected", 545.0, "neutral", label="$545M"),
        ),
        annotations=(Annotation("threshold", value=goal, label=label),),
    )


@pytest.mark.parametrize("kind", ["range_bar", "bullet"])
@pytest.mark.parametrize("goal", [600.0, 470.0])
def test_the_goal_label_stays_inside_the_chart(kind: str, goal: float) -> None:
    """The brief email's What's ahead range bar (236 × 56) cut 'Goal $600M' at the right edge: a
    goal beyond the range sits near the edge and its label was centred on it."""
    w, h = 236, 56
    svg = render_svg(_range(kind, goal, "Goal $600M"), (w, h))
    boxes = _text_boxes(svg)
    assert any(s == "Goal $600M" for s, _a, _b in boxes)
    for s, x0, x1 in boxes:
        assert x0 >= 0 and x1 <= w, (s, x0, x1)
    assert render_png(_range(kind, goal, "Goal $600M"), (w, h))[:4] == b"\x89PNG"
