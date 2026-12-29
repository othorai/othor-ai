# SPDX-License-Identifier: Apache-2.0
"""Good direction (0.40) in the night: forecast breach 2 reads a number's setting (the good way
is good news with no money; a watched number has none; for a range only the part outside it);
tiles under brief rules 3 are red only the bad way; the money tag says good news. Runs sealed
before replay unchanged (forecast breach 1, rules 2)."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest

from othor.briefs import rules
from othor.briefs.tiles import emphasis, tile
from othor.engine.detectors import forecast_breach
from othor.engine.detectors.base import Context, SeriesIndex
from othor.engine.store import Point
from othor.engine.sweep_text import money_tag

RUN = dt.date(2026, 11, 2)
OCT = dt.date(2026, 10, 1)


def _ctx(m: dict, actual: float, versions: dict | None = None) -> Context:
    spec = {"metrics": {"x": {"status": "active", "name": "Gross margin", **m}}, "order": ["x"]}
    pts = [Point("x", "month", "", None, OCT, Decimal(str(actual)))]
    record = [
        {
            "metric": "x",
            "grain": "month",
            "period": OCT.isoformat(),
            "point": "100",
            "lower": "90",
            "upper": "110",
            "as_of": "2026-09-30",
            "method": "ets",
        }
    ]
    return Context(
        spec,
        "h",
        RUN,
        SeriesIndex(pts),
        {},
        forecasts={"of_record": record},
        versions=versions or {},
    )


def _level(ctx):
    (r,) = [x for x in forecast_breach.run(ctx)[0] if x.slots.get("kind") != "goal"]
    return r


INR = {"unit": "inr", "kind": "snapshot"}


def test_version_1_puts_the_rise_at_risk_whatever_the_setting():
    r = _level(_ctx({**INR, "good_when": "up"}, 130, {"forecast_breach": "1"}))
    assert r.version == "1" and r.money == "20.00" and "good_news" not in r.slots


def test_a_rise_the_good_way_is_good_news_with_no_money():
    r = _level(_ctx({**INR, "good_when": "up"}, 130))
    assert r.version == "3" and r.money is None and r.slots["good_news"] is True
    assert r.params["moved_money"] == "20.00"  # clears the floor; never shown
    assert r.params["at_risk_direction"] == "good: up, as its good-direction setting wants"


def test_a_fall_against_it_stays_at_risk():
    r = _level(_ctx({**INR, "good_when": "up"}, 70))
    assert r.money == "20.00" and r.params["at_risk_direction"].startswith("bad: down")


def test_a_watched_number_has_no_money_and_no_good_or_bad():
    r = _level(_ctx({**INR, "good_when": "watch"}, 130))
    assert r.money is None and r.slots["watch"] is True and "good_news" not in r.slots


def test_a_range_puts_at_risk_only_the_part_outside_it():
    m = {**INR, "good_when": "range", "good_low": "80", "good_high": "120"}
    r = _level(_ctx(m, 130))
    assert r.money == "10.00" and r.slots["outside_range"] == "above"  # 130 − 120, not 130 − 110
    inside = _level(_ctx(m, 115))  # outside its band, inside the owner's range
    assert inside.money is None and inside.reason == "inside its range"


DAYS = {"unit": "days", "kind": "snapshot"}  # no ₹ per unit: money can't be worked out
RANGE = {"good_when": "range", "good_low": "80", "good_high": "120"}


@pytest.mark.parametrize("m", [INR, DAYS])
@pytest.mark.parametrize(
    ("actual", "side"),
    [(130, "above"), (70, "below"), (120, None), (80, None), (115, None)],
)
def test_a_range_is_left_with_or_without_money(m, actual, side):
    """#387: where the level is against its range doesn't depend on its money."""
    r = _level(_ctx({**m, **RANGE}, actual))
    assert r.slots.get("outside_range") == side
    if side is None:
        assert r.money is None and r.reason == "inside its range"
        assert r.params["at_risk_direction"] == "inside its range"
    else:
        assert r.money == ("10.00" if m is INR else None) and r.reason != "inside its range"
        assert r.params["at_risk_direction"] == f"bad: {side} its range"
        assert bool(r.money_basis) == (m is INR)


def test_version_2_replays_a_range_left_without_money_as_it_was():
    r = _level(_ctx({**DAYS, **RANGE}, 130, {"forecast_breach": "2"}))
    assert r.version == "2" and "outside_range" not in r.slots
    assert r.params["at_risk_direction"] == "inside its range"


def test_a_goal_wins_over_the_setting():
    ctx = _ctx({**INR, "good_when": "up"}, 130)
    ctx.spec["forecast"] = {"goals": [{"metric": "x", "direction": "at_most", "key": "cap"}]}
    r = _level(ctx)
    assert r.money == "20.00" and r.params["at_risk_direction"] == "bad: up, against the goal cap"


# --- the money tag --------------------------------------------------------------------------


def test_the_money_tag_says_good_news():
    f = {"detector": "changepoint", "direction": "up", "money": None, "money_basis": ""}
    assert money_tag({**f, "slots": {"good_news": True, "good_step": "43600000"}}) == (
        "Up ₹4.36 Cr · good news"
    )
    assert money_tag({**f, "slots": {"good_news": True}}) == "Good news"
    assert money_tag({**f, "slots": {"watch": True}}) == "No money attached"
    assert money_tag({**f, "slots": {}}) == ""  # a run sealed before: as it was


# --- tiles (brief rules 3) --------------------------------------------------------------------


def _tile(m: dict, value: float, goals: list | None = None) -> dict:
    spec = {"metrics": {"x": {"name": "Gross margin per metre", "grain": "month", **m}}}
    if goals:
        spec["forecast"] = {"goals": goals}
    pts = [Point("x", "month", "", None, OCT, Decimal(str(value)))]
    rec = [
        {"metric": "x", "grain": "month", "period": OCT.isoformat(), "lower": "40", "upper": "44"}
    ]
    t = tile(spec, "x", pts, rec, [], RUN)
    assert t is not None
    return t


@pytest.mark.parametrize(
    ("m", "value", "role"),
    [
        ({"good_when": "up"}, 51, "positive"),  # +16% vs band, the good way: green (#166 10)
        ({"good_when": "up"}, 30, "negative"),
        ({"good_when": "down"}, 51, "negative"),
        ({"good_when": "watch"}, 51, "neutral"),
        ({"good_when": "range", "good_low": "30", "good_high": "60"}, 51, "neutral"),
        ({"good_when": "range", "good_low": "30", "good_high": "45"}, 51, "negative"),
        ({}, 51, "negative"),  # no setting: as before
    ],
)
def test_a_tile_outside_its_band_is_red_only_the_bad_way(m, value, role):
    unit = {"unit": "inr_per_metre", "kind": "flow"}
    if m.get("good_when") == "range":
        unit["kind"] = "snapshot"
    with rules.brief_rules("3"):
        t = _tile({**unit, **m}, value)
    assert t["role"] == role
    assert (emphasis(t) == "") == (role != "negative")


def test_a_brief_made_by_rules_2_keeps_its_red_tile():
    with rules.brief_rules("2"):
        t = _tile({"unit": "inr_per_metre", "good_when": "up"}, 51)
    assert t["role"] == "negative" and emphasis(t) == "clear"


def test_the_tile_reads_a_goal_first():
    goals = [{"metric": "x", "direction": "at_most", "key": "g"}]
    with rules.brief_rules("3"):
        t = _tile({"unit": "inr_per_metre", "good_when": "up"}, 51, goals)
    assert t["role"] == "negative"
