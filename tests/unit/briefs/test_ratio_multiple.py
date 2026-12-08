# SPDX-License-Identifier: Apache-2.0
"""#173 (a demo, 27 Nov 2026): Primary ÷ tinting (unit ratio, 2.895) read '290%, down 61.8
points' on the tile and in the Digest but '2.9' in What's ahead. One rule, in the shared
formatter: a ratio is a share (a percent, changes in points) only while its values stay within
0–1 (#138); above 1 it is a multiple ('2.9×', changes in percent), the same on the tile, a
mover, the Digest, What's ahead, Sweep and the charts. A run sealed before replays as it was."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal as D

from othor.briefs import ahead, ordinary, values
from othor.core import fmt
from othor.engine import sweep_text
from othor.engine.finding_charts import _scaled

PREV = dt.date(2026, 11, 9)


def test_a_ratio_above_one_is_a_multiple_everywhere() -> None:
    assert fmt.is_share("ratio", D("0.62")) and not fmt.is_share("ratio", D("2.895"))
    assert fmt.is_share("percent", D("1.4"))  # a percent is always a share
    assert values.text("ratio", D("2.895")) == "2.9×"
    assert values.text("ratio", D("0.62")) == "62%"  # a 0–1 share, as #138 decided
    assert values.rounded("ratio", D("2.895")) == "2.9×"
    assert values.band("ratio", D("2.2"), D("3.6")) == "2.2–3.6×"
    assert values.band("ratio", D("0.9"), D("0.97")) == "90–97%"
    assert ahead._band("ratio", "2.2", "3.6") == "2.2–3.6×"
    assert ahead._one("ratio", "2.895") == "2.9×"
    assert sweep_text._unit({"slots": {"unit": "ratio"}}, D("2.895")) == "2.9×"
    assert sweep_text._unit({"slots": {"unit": "ratio"}}, D("0.62")) == "62%"  # no '.0' (#294)


def test_a_multiple_moves_in_percent_a_share_in_points() -> None:
    assert ordinary._change("ratio", D("2.895"), D("3.513"), "week", PREV) == (
        "down 18% on the week before"
    )
    assert ordinary._change("ratio", D("0.62"), D("0.6"), "week", PREV) == (
        "up 2 points on the week before"
    )


def test_a_multiple_s_charts_are_not_in_percent() -> None:
    assert values.chart_unit("ratio", values.chart_scale("ratio", [D("2.9"), D("3.5")])).type == (
        "times"
    )
    assert values.chart_unit("ratio", values.chart_scale("ratio", [D("0.6")])).type == "percent"
    spec = {"metrics": {"r": {"unit": "ratio"}}}
    assert _scaled(spec, "r", [2.9, 3.5])[0].type == "times"
    assert _scaled(spec, "r", [0.6, 0.7])[0].type == "percent"


def test_a_run_sealed_before_reads_as_it_did() -> None:
    with values.figure_style("2"):
        assert values.text("ratio", D("2.895")) == "290%"
        assert values.band("ratio", D("2.2"), D("3.6")) == "2.2–3.6"
        assert ordinary._change("ratio", D("2.895"), D("3.513"), "week", PREV) == (
            "down 61.8 points on the week before"
        )
        assert values.chart_scale("ratio", [D("2.9")]) is False
