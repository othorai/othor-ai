# SPDX-License-Identifier: Apache-2.0
"""The demo review of 29 Dec 2026: figures and words that contradicted each other on one page
(#541 days without a decimal, #542 usual level beside outside its range, #543 a goal's state)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from othor.briefs import ordinary, values
from othor.core.numbers import N
from othor.engine import sweep_text
from othor.engine.forecast.goals_v2 import tone
from othor.engine.proposals import mark_as
from othor.engine.store import Point
from othor.ontology import goal_link

SPEC = {"metrics": {"dispatch_time": {"name": "Dispatch time", "unit": "days", "grain": "week"}}}


def _breach(actual: str, point: str, lower: str, upper: str) -> dict:
    return {
        "metric": "dispatch_time",
        "direction": "up",
        "slots": {
            "kind": "forecast",
            "unit": "days",
            "grain": "week",
            "period": "2026-12-14",
            "forecast_as_of": "2026-12-13",
            "share": "0.13",
            "actual": actual,
            "point": point,
            "lower": lower,
            "upper": upper,
        },
    }


def _line(f: dict) -> str:
    return sweep_text._breach(f, SPEC)["line"]


# --- #541 -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "said"),
    [("4.47", "4.5 d"), ("4", "4 d"), ("3.98", "4 d"), ("0.8", "0.8 d"), ("45.6", "46 d")],
)
def test_days_under_ten_keep_a_part_of_a_day(days: str, said: str) -> None:
    assert values.text("days", Decimal(days)) == said
    assert N.show(N.days(Decimal(days))) == said


def test_a_breach_in_days_never_says_the_same_figure_twice() -> None:
    line = _line(_breach("4.47", "3.96", "3.82", "4.09"))
    assert "4.5 d against the 4 d expected" in line
    assert "(likely range 3.8–4.1 d)" in line


def test_a_breach_in_tens_of_days_tells_its_figures_apart() -> None:
    line = _line(_breach("46.4", "45.6", "45.2", "46.1"))
    assert "46.4 d against the 45.6 d expected" in line


def test_a_run_sealed_before_replays_its_own_words() -> None:
    with values.figure_style("21"):
        assert values.text("days", Decimal("4.47")) == "4 d"
        assert N.show(N.days(Decimal("4.47"))) == "4 d"
        assert "4 d against the 4 d expected" in _line(_breach("4.47", "3.96", "3.82", "4.09"))


@pytest.mark.parametrize(
    ("value", "before", "said"),
    [
        ("45.1", "44.9", "about the same as Sep"),
        ("4.5", "3.7", "up 0.8 d on Sep"),
        ("46", "43", "up 3 d on Sep"),
    ],
)
def test_a_change_in_days_is_said_to_the_decimals_of_its_level(
    value: str, before: str, said: str
) -> None:
    got = ordinary._change("days", Decimal(value), Decimal(before), "month", dt.date(2026, 9, 1))
    assert got == said


# --- #542 -----------------------------------------------------------------------------------------


def _picture(rec: dict | None) -> str:
    start = dt.date(2026, 10, 5)
    vals = ["2.1", "2.2", "2.0", "2.1", "2.3", "2.2", "2.1", "2.2", "2.3", "2.1", "1.4", "2.2"]
    points = [
        Point(
            metric="dispatch_time",
            grain="week",
            period=start + dt.timedelta(weeks=i),
            breakdown="",
            breakdown_value=None,
            value=Decimal(v),
            complete=True,
        )
        for i, v in enumerate(vals)
    ]
    record = [rec] if rec else []
    return ordinary.movers(SPEC, ["dispatch_time"], points, record, set())[0]["text"]


REC = {"metric": "dispatch_time", "grain": "week", "period": "2026-12-21"}


def test_a_number_outside_its_usual_range_is_never_back_to_its_usual_level() -> None:
    text = _picture({**REC, "lower": "1.5", "upper": "1.8"})
    assert "back to its usual level" not in text
    assert text.endswith("above its usual range.")


@pytest.mark.parametrize("rec", [None, {**REC, "lower": "1.9", "upper": "2.4"}])
def test_a_rebound_inside_its_usual_range_still_is(rec: dict | None) -> None:
    assert "back to its usual level after a slow week" in _picture(rec)


def test_the_rebound_words_of_a_run_sealed_before_stay() -> None:
    with values.figure_style("21"):
        assert "back to its usual level" in _picture({**REC, "lower": "1.5", "upper": "1.8"})


# --- #543 -----------------------------------------------------------------------------------------

GOAL = {"key": "g", "target": "600000000", "projection": "565000000", "on_track": False}
BAND = {"lower": "545000000", "upper": "586000000"}


@pytest.mark.parametrize(
    ("more", "is_", "state", "ask"),
    [
        ({**BAND, "probability": 1}, "off", "off_track", "Mark as off track"),
        (BAND, "off", "off_track", "Mark as off track"),
        ({"lower": "545000000", "upper": "620000000"}, "risk", "at_risk", "Mark as at risk"),
        ({**BAND, "probability": 62}, "risk", "at_risk", "Mark as at risk"),
    ],
)
def test_a_goal_has_one_state_on_its_tag_and_in_a_suggestion(
    more: dict, is_: str, state: str, ask: str
) -> None:
    g = {**GOAL, **more}
    spec = {"metrics": {}, "forecast": {"goals": [{"key": "g", "name": "G", "metric": "m"}]}}
    assert tone(g) == is_
    # the goal test recording it "at risk" never outranks tonight's projection
    got = goal_link.states(spec, [g], at_risk=["g"])[0]
    assert (got.state, got.plain) == (state, state.replace("_", " "))
    assert mark_as(g) == ask
    assert values.goal_tag(is_).lower() == state.replace("_", " ")
