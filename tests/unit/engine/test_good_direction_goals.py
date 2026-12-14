# SPDX-License-Identifier: Apache-2.0
"""#152: a step the way the number's goals want puts no money at risk (#138 decision 3, owner,
25 Nov 2026), with the goals read where the compiled spec keeps them (`forecast.goals`).

Changepoint 3 (0.39.0) looked for goals at the spec's top level, where the compiler never writes
them, so the rule never applied to a real run: on the insurance pilot (run #64, 1 Aug 2026) days
from login to issue fell 3.9 → 2.9 against a goal of "at most 3.5 days" and still showed ₹106 Cr at
risk. Changepoint 4 reads `forecast.goals`; a run made with 3 replays with 3, byte for byte."""

from __future__ import annotations

import numpy as np

from othor.engine.detectors import common
from othor.engine.sweep import current_versions, run_sweep
from tests.detectors.synth import RUN, context, noise, points, spec, weeks

W = weeks(52)


def _goal(direction: str, metric: str = "login", key: str = "issue_time") -> dict:
    """A goal as the compiler writes it into `spec["forecast"]["goals"]` (build.py)."""
    return {
        "key": key,
        "name": "Days from login to issue",
        "metric": metric,
        "target": "3.5",
        "direction": direction,
        "by": "2027-03-31",
        "aggregate": "value",
    }


def _pilot(goals: list[dict] | None = None, version: str | None = None):
    """Days from login to issue, 3.9 a week for most of the year, 2.9 for the last 8 weeks;
    linked to new business premium, ₹12 Cr a week."""
    login = {
        "name": "Days from login to issue",
        "kind": "flow",
        "unit": "days",
        "agg": "avg",
        "at_stake": {"metric": "premium"},
    }
    sp = spec(login=login, premium={"name": "Premium", "kind": "flow", "unit": "inr", "agg": "sum"})
    if goals is not None:
        sp["forecast"] = {"headline": sorted({g["metric"] for g in goals}), "goals": goals}
    x = 3.9 + noise(21, 52, 0.03)
    x[-8:] = 2.9 + noise(22, 8, 0.03)
    pts = points("login", "week", W, x) + points("premium", "week", W, np.full(52, 1.2e8))
    ctx = context(sp, pts)
    if version is not None:
        ctx.versions = {"changepoint": version}
    return sp, pts, ctx


def _login(ctx):
    from othor.engine.detectors.changepoint import run

    (r,) = [y for y in run(ctx)[0] if y.metric == "login"]
    return r


def test_the_pilot_case_a_fall_an_at_most_goal_wants_has_no_money():
    _, _, ctx = _pilot([_goal("at_most")])
    r = _login(ctx)
    assert r.direction == "down" and r.version == "10"
    assert r.money is None and r.money_basis == ""
    assert r.params["at_risk_direction"] == "good: down, as the goal issue_time wants"
    assert r.params["linked_metric"] == "premium"  # provenance keeps the link
    assert "at_risk_fraction_used" not in r.params and "money_unsized" not in r.slots


def test_the_same_fall_against_an_at_least_goal_keeps_its_money():
    _, _, ctx = _pilot([_goal("at_least")])
    r = _login(ctx)
    assert r.params["at_risk_direction"] == "bad: down, against the goal issue_time"
    assert r.money is not None and float(r.money) > 0


def test_without_a_goal_the_direction_is_unknown_and_the_step_is_priced():
    _, _, ctx = _pilot()
    r = _login(ctx)
    assert r.money is not None and "at_risk_direction" not in r.params
    _, _, other = _pilot([_goal("at_most", metric="premium", key="g_premium")])
    assert "at_risk_direction" not in _login(other).params  # another number's goal
    _, _, mixed = _pilot([_goal("at_most"), _goal("at_least", key="other")])
    assert "at_risk_direction" not in _login(mixed).params  # goals that disagree


def test_goals_at_the_spec_top_level_are_not_where_a_compiled_spec_keeps_them():
    _, _, ctx = _pilot()
    ctx.spec["goals"] = [_goal("at_most")]  # not the compiled shape: read nowhere from 4 on
    assert "at_risk_direction" not in _login(ctx).params


def test_the_goals_read_are_the_ones_the_goal_states_read():
    """One place goals are read from a compiled spec (goal_link.states reads the same list)."""
    from othor.ontology.goal_link import states

    sp, _, _ = _pilot([_goal("at_most"), _goal("at_least", metric="premium", key="g_premium")])
    assert sorted(g["key"] for g in common.spec_goals(sp)) == [g.key for g in states(sp)]
    assert common.spec_goals({}) == [] and common.spec_goals({"forecast": {}}) == []


def test_the_finding_brief_and_home_read_no_money_and_the_test_tab_says_why():
    """The money on a finding is the Sweep's stored value (Home, the brief and the finding page
    read it from findings.json); a step the goal wants carries none anywhere, and since
    changepoint 5 reads as good news."""
    from othor.web.sweep_view import at_risk_setting

    sp, pts, ctx = _pilot([_goal("at_most")])
    out = run_sweep(sp, "h", RUN, [], pts, {}, {"detector_versions": current_versions()})
    for f in out.findings:
        if f["metric"] == "login":
            # 0.40 (changepoint 5): good news, still no money anywhere
            assert f["money"] is None and f["text"].get("money", "") == "Good news"
    (res,) = [r for r in out.results if r["detector"] == "changepoint" and r["metric"] == "login"]
    assert res["money"] is None
    _, text = at_risk_setting(_login(ctx).params, sp) or ("", "")
    assert text.startswith("None: it moved the way its goal wants · linked to Premium")


def test_a_run_made_with_changepoint_3_replays_with_its_money():
    """Run #64's shape: made with 0.39.0 (changepoint 3), it keeps the money it stored."""
    sp, pts, ctx = _pilot([_goal("at_most")], version="3")
    r = _login(ctx)
    assert r.version == "3" and r.money is not None and "at_risk_direction" not in r.params
    new = run_sweep(sp, "h", RUN, [], pts, {}, {"detector_versions": current_versions()})
    old = run_sweep(sp, "h", RUN, [], pts, {}, {"detector_versions": {"changepoint": "3"}})
    again = run_sweep(sp, "h", RUN, [], pts, {}, {"detector_versions": {"changepoint": "3"}})
    assert again.doc["results_hash"] == old.doc["results_hash"] != new.doc["results_hash"]
    assert again.doc["findings_hash"] == old.doc["findings_hash"]


def test_a_new_run_names_changepoint_5():
    assert (
        current_versions()["changepoint"] == "10"
    )  # 5, 6 (0.43.3), 7 (0.44: carry-over), 8 (0.48: #289), 9 (0.49.1: #297), 10 (#397)
