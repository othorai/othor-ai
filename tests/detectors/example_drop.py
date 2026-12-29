# SPDX-License-Identifier: Apache-2.0
"""The worked example of docs/adding-a-check.md: a check called `weekly_drop`.

It looks at each weekly ₹ number and asks whether the latest week is much lower than the
twelve weeks before it. It is a teaching check: it lives under tests/ and is never registered at
import, so it is not one of the core's checks and changes no run. A test puts it in the registry
for its own duration (see test_example_drop.py)."""

from __future__ import annotations

from decimal import Decimal

import numpy as np
from scipy import stats

from othor.engine.detectors import common
from othor.engine.detectors.base import Context, Coverage, Result, Spec, dec, finite, pval

NAME = "weekly_drop"
VERSION = "1"
STRONG_DROP = 0.20  # the latest week is at least a fifth below the usual level


def run(ctx: Context) -> tuple[list[Result], Coverage]:
    cfg = ctx.config(NAME)
    weeks = int(cfg.get("weeks", 12))  # how many weeks before the latest make the usual level
    results: list[Result] = []
    for metric in ctx.active_metrics():  # the spec's order: the same on every run
        series = ctx.series.get(metric, "week")
        if series is None or common.unit(ctx, metric) != "inr":
            continue
        results.append(_test(ctx, metric, series.periods, series.values, weeks))
    eligible = sum(1 for r in results if r.eligible)
    if not results:
        return [], Coverage(NAME, "could_not_run", 0, 0, "metrics", needs="a weekly rupee number")
    return results, Coverage(
        NAME, "ran" if eligible else "could_not_run", eligible, len(results), "metrics"
    )


def _test(ctx: Context, metric: str, periods: tuple, values: np.ndarray, weeks: int) -> Result:
    start = periods[-weeks - 1] if len(periods) > weeks else periods[0]
    r = Result(
        detector=NAME,
        version=ctx.version(NAME, VERSION),
        series=[f"{metric}|week||"],
        metric=metric,
        breakdown="",
        breakdown_value=None,
        window=(start, periods[-1]),
        statistic=None,
        p_value=None,
        effect=None,
        strong=False,
        direction="down",
        money=None,
        money_basis="",
        family=common.family(ctx, metric),
    )
    latest = float(values[-1])
    usual = finite(values[-weeks - 1 : -1])  # the latest week is never part of its own baseline
    if len(usual) < weeks or not np.isfinite(latest):
        r.eligible, r.reason = False, "insufficient history"
        return r
    mean, sd = float(np.mean(usual)), float(np.std(usual, ddof=1))
    if sd == 0 or mean <= 0:
        r.eligible, r.reason = False, "no spread to compare with"
        return r
    # a prediction test: how surprising is one new week, given the weeks before it?
    t = (mean - latest) / (sd * np.sqrt(1 + 1 / len(usual)))
    drop = (mean - latest) / mean
    r.statistic = dec(float(t))
    r.p_value = pval(float(stats.t.sf(t, len(usual) - 1)))
    r.effect = dec(drop)
    r.strong = drop >= STRONG_DROP
    r.state_hint = "assessed"
    if latest < mean:  # money is the shortfall this week, in rupees; a rise has none
        r.money = dec(mean - latest, places=Decimal("0.01"))
        r.money_basis = f"the gap between {metric} this week and its usual level"
    r.slots = {"usual": dec(mean, Decimal("0.01")), "latest": dec(latest, Decimal("0.01"))}
    r.params = {"weeks": weeks}
    return r


SPEC = Spec(NAME, VERSION, "Weekly drop", run)
