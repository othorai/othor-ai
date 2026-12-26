# SPDX-License-Identifier: Apache-2.0
"""Runs made by older code replay with today's code (non-negotiable 2, #138). Each fixture in
tests/fixtures/old_sweeps was written by an older commit's code on the same small world
(`world.py`, made with `make.py`):

- changepoint1_rising1.json: 12a258a8^ (before 24 Nov: a non-₹ step has no money; the spread's
  start is the search's first week)
- changepoint2_rising1.json: 65097ec1 (0.37.0: the linked ₹ in full; the old start)
- changepoint2_rising2.json: 264bf041 (rising variance v2, before #138)
- changepoint3_rising2_goals.json: 3e9074ae (0.39.0, changepoint 3) on the world with its goal
  (`--goals`): 3 priced a step the way the goal wants, 4 doesn't (#152)
- changepoint4_rising3_directions.json: 85366f84 (0.39.2, changepoint 4) on the world with good
  directions (`--directions`, 0.40): 4 never read `good_when`; 5 does

Their contexts named no versions, so replay reads them from the stored results
(`sweep.stored_versions`), and today's code must give the same bytes."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from othor.engine.sweep import current_versions, stored_versions
from othor.ontology.compiler.api import canonical

# the open core's Sweep only, whatever plug-in an earlier test in this process loaded
pytestmark = pytest.mark.usefixtures("core_detectors")

HERE = Path(__file__).resolve().parents[2] / "fixtures" / "old_sweeps"
_spec = importlib.util.spec_from_file_location("old_sweeps_world", HERE / "world.py")
assert _spec is not None and _spec.loader is not None
world = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(world)

MADE = {
    "changepoint1_rising1": {"changepoint": "1", "rising_variance": "1"},
    "changepoint2_rising1": {"changepoint": "2", "rising_variance": "1"},
    "changepoint2_rising2": {"changepoint": "2", "rising_variance": "2"},
    "changepoint3_rising2_goals": {"changepoint": "3", "rising_variance": "2"},
    "changepoint4_rising3_directions": {"changepoint": "4", "rising_variance": "3"},
}


@pytest.mark.parametrize("name", sorted(MADE))
def test_a_sweep_made_by_older_code_replays_byte_for_byte(name):
    stored = (HERE / f"{name}.json").read_text()
    versions = stored_versions(json.loads(stored)["results"])
    assert versions == MADE[name]
    goals, directions = name.endswith("_goals"), name.endswith("_directions")
    # as replay does (`replay.sealed_style`): a context that names no figure style replays in
    # style 1, so words added later (text version 3, 0.42.2: "₹48 Cr involved") stay off
    from othor.briefs.values import figure_style

    with figure_style("1"):
        made = world.sweep({"detector_versions": versions}, goals, directions)
    assert canonical(made) + "\n" == stored
    # with today's versions it would not: the bump is real, and replay must not use them
    assert canonical(world.sweep({}, goals, directions)) + "\n" != stored


def test_changepoint_4_takes_the_money_off_the_step_the_goal_wants():
    """#152: the step 0.39.0 priced (the goal wants the share up, and up it went) has none."""
    old = json.loads((HERE / "changepoint3_rising2_goals.json").read_text())
    now = world.sweep({}, True)

    def away(doc):
        rs = doc["results"]
        return next(r for r in rs if r["detector"] == "changepoint" and r["metric"] == "away")

    assert away(old)["money"] is not None and away(now)["money"] is None
    assert away(now)["params"]["at_risk_direction"] == "good: up, as the goal away_goal wants"


def _kept_here(versions):
    """The world has no forecasts, no pairs, no entities, no regions and no per-event values:
    forecast breach, broken relationship, lead/lag, missing records, bimodal average,
    concentration and net hiding gross record nothing; no reconciliation rule either, so
    cross-source records nothing."""
    gone = ("forecast_breach", "broken_relationship", "missing_records", "lead_lag")
    gone = (*gone, "bimodal_average", "concentration", "net_hiding_gross", "cross_source")
    return {k: v for k, v in versions.items() if k not in gone}


def test_a_new_run_names_its_versions_and_runs_them():
    now = world.sweep({"detector_versions": current_versions()})
    assert now == world.sweep({})
    assert stored_versions(now["results"]) == _kept_here(current_versions())


def test_changepoint_5_reads_the_good_direction():
    """0.40: the share and the cash stepped the way their setting wants: good news, no money
    (the cash's ₹ step kept to show); the stock left its 18–26 day range: only the days above 26
    are at risk, less than 4 put on the whole step."""
    old = json.loads((HERE / "changepoint4_rising3_directions.json").read_text())
    now = world.sweep({}, False, True)

    def step(doc, metric):
        rs = doc["results"]
        return next(
            r
            for r in rs
            if r["detector"] == "changepoint" and r["metric"] == metric and not r["breakdown"]
        )

    for m in ("away", "cash"):
        assert step(old, m)["money"] is not None and step(now, m)["money"] is None
        assert step(now, m)["slots"]["good_news"] is True
        assert step(now, m)["params"]["at_risk_direction"].startswith("good: up")
    assert step(now, "cash")["slots"]["good_step"] == step(old, "cash")["money"]
    assert "good_step" not in step(now, "away")["slots"]  # its ₹ is another number's
    stock = step(now, "stock")
    assert 0 < float(stock["money"]) < float(step(old, "stock")["money"])
    assert stock["slots"]["outside_range"] == "above"
    assert (float(stock["slots"]["good_low"]), float(stock["slots"]["good_high"])) == (18, 26)
    # good news still clears the floor: it is a finding, with no money
    found = {f["metric"]: f for f in now["findings"]}
    assert found["cash"]["money"] is None and found["away"]["money"] is None


def test_a_context_named_before_forecast_breach_was_kept_runs_its_first_version():
    from othor.engine.sweep import sealed_versions

    old = sealed_versions({"detector_versions": {"changepoint": "4", "rising_variance": "3"}})
    assert old == {
        "changepoint": "4",
        "rising_variance": "3",
        "forecast_breach": "1",
        "broken_relationship": "1",  # kept from 0.41 (#168): a context named before ran 1
        "missing_records": "1",  # kept from 0.42.1: a context named before ran 1
        "lead_lag": "1",  # kept from 10 Dec 2026 (levels, the night's pool)
        "bimodal_average": "1",  # kept from 18 Dec 2026 (#426, #427)
        "concentration": "1",  # kept from 25 Dec 2026
        "net_hiding_gross": "1",  # a context named before ran 1 (no row was left out)
        "cross_source": "1",  # a context named before ran 1 (the last two both report, #335)
    }
    assert sealed_versions({}) == {}
    assert sealed_versions({"detector_versions": current_versions()}) == current_versions()


def test_stored_versions_reads_only_the_kept_detectors():
    rs = [
        {"detector": "changepoint", "version": "2"},
        {"detector": "changepoint", "version": "2"},
        {"detector": "process_artefact", "version": "1"},
    ]
    assert stored_versions(rs) == {"changepoint": "2"}  # rising variance: none stored, current


def test_a_new_run_carries_both_rules_and_an_old_one_neither():
    """0.39: a run made tonight names its detector versions (#138) and the bar to stay open
    (#142); the two live side by side in one context, and a run sealed before both (neither key)
    still replays byte for byte (the parametrised test above)."""
    both = {"detector_versions": current_versions(), "fdr_keep": {"q": "0.05"}}
    once, again = world.sweep(dict(both)), world.sweep(dict(both))
    assert canonical(once) == canonical(again)
    assert stored_versions(once["results"]) == _kept_here(current_versions())
    tested = [r for r in once["results"] if (r.get("params") or {}).get("fdr_q")]
    assert tested and all(r["params"].get("keep_q") == "0.05" for r in tested)
    neither = world.sweep({})
    assert all("keep_q" not in (r.get("params") or {}) for r in neither["results"])
