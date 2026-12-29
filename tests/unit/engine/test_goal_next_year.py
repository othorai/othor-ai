# SPDX-License-Identifier: Apache-2.0
"""A goal can be set for a fiscal year that hasn't started. The forecast months left in this year
come before the goal's own year, so they are no part of its total."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from othor.engine.detectors.base import SeriesIndex
from othor.engine.forecast import goals_v2
from othor.engine.forecast.store import goals
from tests.detectors.synth import points

DONE = [dt.date(2026, m, 1) for m in range(4, 13)]  # Apr-Dec 2026 actuals, 10 a month
AHEAD = [dt.date(2027 + (m - 1) // 12, (m - 1) % 12 + 1, 1) for m in range(1, 16)]  # to Mar 2028


def _spec(by: str) -> dict:
    goal = {"key": "fy", "metric": "rev", "target": "140", "by": by}
    return {"forecast": {"goals": [{**goal, "aggregate": "fiscal_year_total"}]}}


def _record(by: str) -> dict:
    rows = [
        {
            "metric": "rev",
            "grain": "month",
            "period": m.isoformat(),
            "point": "10",
            "lower": "9",
            "upper": "11",
            "reconstructed": False,
        }
        for m in AHEAD
    ]
    (g,) = goals(_spec(by), SeriesIndex(points("rev", "month", DONE, [10] * 9)), rows)
    return g


def _chance(by: str) -> dict:
    v2 = {"rev": [{"period": m.isoformat(), "p10": "9", "p50": "10", "p90": "11"} for m in AHEAD]}
    (g,) = goals_v2.goals(_spec(by), {"rev": [(d, 10.0) for d in DONE]}, v2, {})
    return g


def test_next_years_projection_leaves_out_this_years_months() -> None:
    g = _record("2028-03-31")
    # April 2027-March 2028, 12 x 10; January-March 2027 belong to the year before
    assert Decimal(g["to_date"]) == 0 and Decimal(g["projection"]) == 120
    assert Decimal(g["lower"]) == 108 and Decimal(g["upper"]) == 132
    assert Decimal(g["short_by"]) == 20 and g["on_track"] is False


def test_next_years_chance_leaves_out_this_years_months() -> None:
    g = _chance("2028-03-31")
    assert g["projection"] == "120.00" and g["short_by"] == "20.00"
    assert g["probability"] <= goals_v2.OFF_TRACK


def test_this_years_goal_is_unchanged() -> None:
    # nine actual months and the three left: 120 either way
    assert Decimal(_record("2027-03-31")["projection"]) == 120
    assert _chance("2027-03-31")["projection"] == "120.00"
