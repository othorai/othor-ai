# SPDX-License-Identifier: Apache-2.0
"""Monthly and quarterly goals (0.43, #206: "at least ₹5 Cr every month" was drafted as a ₹5 Cr
yearly goal). A goal with a `period` is tested each night on the current month or quarter: the
months of it already complete plus tonight's forecast for the rest, the same deterministic
projection a yearly goal uses. A goal without one is tested exactly as before (sealed runs
replay as they were)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from othor.engine.detectors.base import SeriesIndex
from othor.engine.forecast import goals_v2
from othor.engine.forecast.store import goals
from othor.ontology.types import validate_body
from tests.detectors.synth import points


def _goal(period: str, target: str = "50") -> dict:
    return {
        "key": f"rev_each_{period}",
        "name": "Revenue",
        "metric": "rev",
        "target": target,
        "by": "2027-03-31",
        "direction": "at_least",
        "aggregate": "value",
        "period": period,
    }


def _rows(months, point="60", lo="55", hi="65"):
    return [
        {
            "metric": "rev",
            "grain": "month",
            "period": m.isoformat(),
            "point": point,
            "lower": lo,
            "upper": hi,
            "reconstructed": False,
        }
        for m in months
    ]


AHEAD = [dt.date(2026, 11, 1), dt.date(2026, 12, 1), dt.date(2027, 1, 1)]


def test_window_month_and_fiscal_quarter() -> None:
    by = dt.date(2027, 3, 31)
    last = dt.date(2026, 10, 1)  # October complete: November is this month
    assert goals_v2.period_window("month", by, last) == (dt.date(2026, 11, 1), dt.date(2026, 11, 1))
    # quarters end with the goal's year: Jan–Mar, Oct–Dec …; November is in Oct–Dec
    assert goals_v2.period_window("quarter", by, last) == (
        dt.date(2026, 10, 1),
        dt.date(2026, 12, 1),
    )
    assert goals_v2.period_window("month", by, dt.date(2027, 3, 1)) is None  # the goal is over


def test_a_monthly_goal_is_tested_on_this_month() -> None:
    months = [dt.date(2026, m, 1) for m in range(4, 11)]
    index = SeriesIndex(points("rev", "month", months, [50] * 7))
    (g,) = goals({"forecast": {"goals": [_goal("month", "50")]}}, index, _rows(AHEAD))
    assert g["period"] == "month" and g["period_from"] == "2026-11-01"
    assert g["period_to"] == "2026-11-30"
    assert Decimal(g["projection"]) == 60 and Decimal(g["short_by"]) == -10
    assert g["on_track"] is True and g["to_date"] is None


def test_a_quarterly_goal_adds_the_complete_months_of_the_quarter() -> None:
    months = [dt.date(2026, m, 1) for m in range(4, 11)]  # October done: 50
    index = SeriesIndex(points("rev", "month", months, [50] * 7))
    (g,) = goals({"forecast": {"goals": [_goal("quarter", "200")]}}, index, _rows(AHEAD))
    # October 50 + November 60 + December 60
    assert Decimal(g["to_date"]) == 50 and Decimal(g["projection"]) == 170
    assert Decimal(g["lower"]) == 160 and Decimal(g["upper"]) == 180
    assert g["on_track"] is False and g["period_to"] == "2026-12-31"


def test_the_chance_of_this_month() -> None:
    actuals = {"rev": [(dt.date(2026, m, 1), 50.0) for m in range(4, 11)]}
    v2 = {"rev": [{"period": m.isoformat(), "p10": "40", "p50": "45", "p90": "50"} for m in AHEAD]}
    (g,) = goals_v2.goals({"forecast": {"goals": [_goal("month", "50")]}}, actuals, v2, {})
    sd = 10 / goals_v2.WIDTH_SD
    assert g["probability"] == goals_v2.probability(45, sd, 50, "at_least")
    assert g["projection"] == "45.00" and g["period"] == "month"


def test_a_goal_without_a_period_is_as_before() -> None:
    """The yearly goal's entry has no period keys (stored results and goldens keep their shape)."""
    months = [dt.date(2026, m, 1) for m in range(4, 11)]
    index = SeriesIndex(points("rev", "month", months, [50] * 7))
    fy = {**_goal("month", "600"), "aggregate": "fiscal_year_total"}
    fy.pop("period")
    rows = _rows([*AHEAD, dt.date(2027, 2, 1), dt.date(2027, 3, 1)])
    (g,) = goals({"forecast": {"goals": [fy]}}, index, rows)
    assert "period" not in g and Decimal(g["projection"]) == 650


def test_the_goal_record_takes_a_period() -> None:
    body = validate_body("goal", {k: v for k, v in _goal("quarter").items() if k != "key"})
    assert body["period"] == "quarter"
    yearly = validate_body(
        "goal", {**{k: v for k, v in _goal("month").items() if k != "key"}, "period": None}
    )
    assert "period" not in yearly
    with pytest.raises(ValueError):
        validate_body("goal", {**{k: v for k, v in _goal("week").items() if k != "key"}})
