# SPDX-License-Identifier: Apache-2.0
"""A goal for a fiscal year that starts in March is due on 29 Feb in a leap year. The year before
has no 29 Feb, so working out where the goal's year starts failed, and the night with it."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

from othor.engine.detectors import forecast_breach
from othor.engine.detectors.base import SeriesIndex
from othor.engine.forecast import goals_v2
from othor.engine.forecast.store import goals
from othor.ontology.goal_targets import fiscal_year_end
from tests.detectors.synth import points

BY = fiscal_year_end(dt.date(2027, 12, 15), 3)
SPEC = {
    "forecast": {
        "goals": [
            {
                "key": "fy",
                "metric": "rev",
                "target": "600",
                "by": BY.isoformat(),
                "aggregate": "fiscal_year_total",
            }
        ]
    }
}
DONE = [dt.date(2027, m, 1) for m in range(1, 12)]  # Jan–Nov; the year starts in March
AHEAD = ["2027-12-01", "2028-01-01", "2028-02-01"]


def _projected() -> dict:
    rows = [
        {
            "metric": "rev",
            "grain": "month",
            "period": m,
            "point": "60",
            "lower": "55",
            "upper": "65",
            "reconstructed": False,
        }
        for m in AHEAD
    ]
    (g,) = goals(SPEC, SeriesIndex(points("rev", "month", DONE, [50] * 11)), rows)
    return g


def test_the_projection_counts_from_march() -> None:
    assert dt.date(2028, 2, 29) == BY
    g = _projected()
    # March–November (9 × 50) and 3 forecast months × 60; January and February are last year's
    assert Decimal(g["to_date"]) == 450 and Decimal(g["projection"]) == 630


def test_the_chance_counts_from_march() -> None:
    v2 = {"rev": [{"period": m, "p10": "55", "p50": "60", "p90": "65"} for m in AHEAD]}
    (g,) = goals_v2.goals(SPEC, {"rev": [(d, 50.0) for d in DONE]}, v2, {})
    assert g["to_date"] == "450.00" and g["projection"] == "630.00"


def test_the_goals_finding_covers_its_year(monkeypatch) -> None:
    seen = {}

    def result(_ctx, _metric, _grain, window):
        seen["window"] = window
        return SimpleNamespace()

    monkeypatch.setattr(forecast_breach, "_result", result)
    forecast_breach._goal(None, {**_projected(), "lower": None})  # type: ignore[arg-type]
    assert seen["window"] == (dt.date(2027, 3, 1), BY)
