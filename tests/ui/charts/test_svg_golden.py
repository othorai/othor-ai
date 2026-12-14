# SPDX-License-Identifier: Apache-2.0
"""Golden SVGs for every chart kind on 9c; byte-identical across runs (docs/12)."""

import os
from html import escape
from pathlib import Path

import pytest

from othor.charts.svg import render_svg
from othor.web.components_demo import demo_specs

GOLDEN = Path(__file__).parent / "golden"
SPECS = demo_specs()
SIZES = {
    "sparkline_below": (120, 36),
    "sparkline_neutral": (120, 36),
    "sparkline_on_track": (120, 36),
    "bars_contribution": (380, 110),
    "bars_share": (300, 90),
    "sparkline_marks": (1000, 76),
    # 0.41: the Sweep charts' pieces at the sizes they are drawn
    "columns_lead": (620, 150),
    "columns_limit": (520, 160),
    "columns_watch": (620, 150),
    "line_two_scales": (620, 190),
    "line_breach_good": (520, 160),
    "sparkline_outside": (300, 56),
}


def _good(spec) -> bool:
    roles = [s.role for s in spec.series] + [c.role for c in spec.categories]
    roles += [a.role for a in spec.annotations] + ([spec.band.role] if spec.band else [])
    return "good" in roles


@pytest.mark.parametrize("name", sorted(SPECS))
def test_golden(name: str) -> None:
    svg = render_svg(SPECS[name], SIZES.get(name, (400, 160)))
    path = GOLDEN / f"{name}.svg"
    if os.environ.get("OTHOR_UPDATE_GOLDEN") == "1" or not path.exists():
        path.write_text(svg)
    assert svg == path.read_text(), (
        f"{name} changed; review it and rerun with OTHOR_UPDATE_GOLDEN=1"
    )


@pytest.mark.parametrize("name", sorted(SPECS))
def test_deterministic_no_green_and_alt_text(name: str) -> None:
    a, b = render_svg(SPECS[name]), render_svg(SPECS[name])
    assert a == b
    # green only for a move the number's good direction reads as good (role `good`, owner 26 Nov
    # 2026); never otherwise
    assert ("#1B8A4A" in a.upper()) == _good(SPECS[name])
    assert escape(SPECS[name].alt_text) in a
