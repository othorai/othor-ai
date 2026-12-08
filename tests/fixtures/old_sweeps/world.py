# SPDX-License-Identifier: Apache-2.0
"""A small Sweep world whose results depend on the kept detector versions (#138): a share with no
₹ of its own steps up and is linked to sales (changepoint 1: no money; 2: sales in full; 3: the
share of it the step says), and a plant's dispatch time widens 30 days back while its level holds
(rising variance 1: the start is the search's first week; 2: the week it widened). With `goals`
(#152), the share also carries a goal that wants it up, in the compiled spec's place for goals
(`forecast.goals`): changepoint 3 never read it there and priced the step; 4 reads it and puts no
money at risk on a step the way the goal wants. With `directions` (0.40), the numbers carry a
good direction (`good_when`): the share is good when up, a cash balance (a ₹ stock) steps up and
is good when up, and a stock in days leaves its 18–26 day range: changepoint 4 never read the
setting and priced the share's and the cash's steps in full; 5 reads them as good news and puts
at risk only the stock's days above 26.

Self-contained (numpy and the engine's Point only), so the code of an older commit can import it
by path and write what it made: `python make.py <out.json>` with that commit's code first on the
path. The JSON files beside it were made that way; `tests/unit/engine/test_old_sweeps_replay.py`
replays them with today's code."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import numpy as np

RUN = dt.date(2026, 11, 2)
WEEKS = [dt.date(2026, 10, 26) - dt.timedelta(weeks=51 - i) for i in range(52)]
DAYS = [RUN - dt.timedelta(days=140 - i) for i in range(140)]


def _noise(seed: int, n: int, sd: float) -> np.ndarray:
    return np.random.default_rng(seed).normal(0, sd, n)


GOAL = {
    "key": "away_goal",
    "name": "Scans away",
    "metric": "away",
    "target": "0.04",
    "direction": "at_least",
    "by": "2027-03-31",
    "aggregate": "value",
}


def spec(goals: bool = False, directions: bool = False) -> dict[str, Any]:
    from othor.ontology.compiler.build import DETECTOR_DEFAULTS

    metrics = {
        "away": {
            "name": "Scans away",
            "kind": "flow",
            "unit": "percent",
            "agg": "avg",
            "at_stake": {"metric": "sales"},
        },
        "sales": {"name": "Sales", "kind": "flow", "unit": "inr", "agg": "sum"},
        "lead": {
            "name": "Dispatch time",
            "kind": "flow",
            "unit": "days",
            "agg": "avg",
            "breakdowns": ["plant"],
            "at_stake": {"metric": "rev"},
        },
        "rev": {"name": "Line revenue", "kind": "flow", "unit": "inr", "agg": "sum"},
    }
    if directions:
        metrics["away"]["good_when"] = "up"
        metrics["cash"] = {
            "name": "Cash balance",
            "kind": "snapshot",
            "unit": "inr",
            "agg": "last",
            "good_when": "up",
        }
        metrics["stock"] = {
            "name": "Finished stock",
            "kind": "snapshot",
            "unit": "days",
            "agg": "last",
            "at_stake": {"metric": "sales"},
            "good_when": "range",
            "good_low": "18",
            "good_high": "26",
        }
    out: dict[str, Any] = {
        "metrics": {k: {"status": "active", "type": "base", **m} for k, m in metrics.items()},
        "order": sorted(metrics),
        "breakdowns": {"plant": {"name": "Plant"}},
        "detectors": DETECTOR_DEFAULTS,
        "suppressions": [],
        "rules": [],
    }
    if goals:
        out["forecast"] = {"headline": ["away"], "goals": [GOAL]}
    return out


def points(directions: bool = False) -> list[Any]:
    from othor.engine.store import Point

    def pts(metric, grain, periods, values, breakdown="", value=None):
        return [
            Point(metric, grain, breakdown, value, p, Decimal(str(round(float(v), 6))), False)
            for p, v in zip(periods, values, strict=True)
        ]

    away = 0.032 + _noise(11, 52, 0.0004)
    away[-8:] += 0.006
    lead = 4.1 + _noise(1, 140, 0.4)
    lead[-30:] = 4.1 + _noise(2, 30, 1.2)
    extra = []
    if directions:
        cash = 20_000_000.0 + _noise(21, 52, 150_000)
        cash[-8:] += 6_000_000.0
        stock = 22.0 + _noise(31, 52, 0.4)
        stock[-8:] += 9.0
        extra = pts("cash", "week", WEEKS, cash) + pts("stock", "week", WEEKS, stock)
    return extra + (
        pts("away", "week", WEEKS, away)
        + pts("sales", "week", WEEKS, np.full(52, 60_000_000.0))
        + pts("lead", "day", DAYS, lead, "plant", "Coimbatore")
        + pts("rev", "day", DAYS, np.full(140, 200_000.0), "plant", "Coimbatore")
    )


def sweep(context: dict[str, Any], goals: bool = False, directions: bool = False) -> dict[str, Any]:
    from othor.engine.sweep import run_sweep

    out = run_sweep(spec(goals, directions), "old-sweeps", RUN, [], points(directions), {}, context)
    keep = ("changepoint", "rising_variance")
    return {
        "results": [r for r in out.results if r["detector"] in keep],
        "findings": [f for f in out.findings if f["detector"] in keep],
        "results_hash": out.doc["results_hash"],
        "findings_hash": out.doc["findings_hash"],
    }
