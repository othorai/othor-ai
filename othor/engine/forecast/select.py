# SPDX-License-Identifier: Apache-2.0
"""The method chosen by its own track record (v0.19, M19.1).

For each of the last `BACKTEST` complete periods, every candidate is fitted on the data before it
and forecasts that one period (a rolling origin). The candidate with the lowest mean absolute
error wins, and it must beat the plain baseline (seasonal-naive when a full cycle exists, else the
last value) by at least `BEAT`, or the baseline is used. Periods inside a known pattern are left
out of the scoring (and masked in every fit, as before). Ties go to the earlier candidate in the
fixed order. Pure and deterministic: no model, no clock.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import numpy as np

from othor.engine.forecast.ets import MIN_POINTS, baseline_name, candidates, forecast_named, masked

BACKTEST = 12  # origins: the last 12 complete periods
BEAT = 0.05  # a candidate must beat the baseline's error by at least 5%
MIN_ORIGINS = 4  # fewer scored origins: too little history to test a method


# which past periods a method is tested on: 1 (the last BACKTEST periods, less those a known pattern
# touched), 2 (0.61.21, #560: when that leaves under MIN_ORIGINS, the last BACKTEST periods no known
# pattern touched, however far back: a customer's two-month pause had left every weekly number
# without a forecast). Sealed in a run's context, so an older night replays as it was made
TEST_RULES = 2


def sealed_test_rules(context: dict[str, Any] | None) -> int:
    """The test rules a run's context names; one stored before it named them ran rules 1."""
    return int((context or {}).get("test_rules") or 1)


def q(v: float, places: str = "0.000001") -> str:
    return str(Decimal(repr(float(v))).quantize(Decimal(places)))


@dataclass(frozen=True)
class Selection:
    method: str
    baseline: str
    scores: dict[str, dict[str, Any]]  # name -> {"mae", "mape", "n"}
    errors: tuple[float, ...]  # the chosen method's one-step errors (forecast - actual)
    actuals: tuple[float, ...] = field(default=())
    origins: tuple[int, ...] = field(default=())  # the scored periods' indexes


def backtest(
    values: list[float], grain: str, mask: list[bool] | None = None, rules: int = TEST_RULES
) -> dict[str, list[tuple[int, float]]]:
    """Each method's one-step forecasts at each scored origin: name -> [(origin, forecast)]."""
    y = np.asarray(values, dtype=float)
    m = np.asarray(mask if mask is not None else [False] * len(y), dtype=bool)
    n = len(y)
    names = [*candidates(grain, n), baseline_name(grain, n)]
    out: dict[str, list[tuple[int, float]]] = {name: [] for name in names}
    scored = [i for i in range(MIN_POINTS, n) if not m[i] and np.isfinite(y[i])]
    recent = [i for i in scored if i >= n - BACKTEST]  # a known-pattern period isn't scored
    if rules >= 2 and len(recent) < MIN_ORIGINS:
        recent = scored[-BACKTEST:]
    for i in recent:
        train = masked(y[:i], m[:i])
        for name in names:
            got = forecast_named(name, train, grain, 1)
            if got is not None:
                out[name].append((i, float(got[0])))
    return out


def select(
    values: list[float], grain: str, mask: list[bool] | None = None, rules: int = TEST_RULES
) -> Selection | None:
    """The chosen method and every candidate's score; None with too little history to test."""
    y = np.asarray(values, dtype=float)
    base = baseline_name(grain, len(y))
    runs = backtest(values, grain, mask, rules)
    # score every method on the same origins: the ones where the baseline and it both forecast
    origins = {i for i, _ in runs[base]}
    if len(origins) < MIN_ORIGINS:
        return None
    scores: dict[str, dict[str, Any]] = {}
    errs: dict[str, list[float]] = {}
    for name, got in runs.items():
        if {i for i, _ in got} != origins:
            continue  # a method that failed on any origin is out
        e = [f - y[i] for i, f in sorted(got)]
        a = [y[i] for i, _ in sorted(got)]
        mae = float(np.mean(np.abs(e)))
        pct = [abs(x) / abs(v) for x, v in zip(e, a, strict=True) if v]
        scores[name] = {
            "mae": q(mae),
            "mape": q(float(np.mean(pct)) if pct else 0.0, "0.0001"),
            "n": len(e),
        }
        errs[name] = e
    if base not in scores:
        return None
    best = base
    for name in candidates(grain, len(y)):
        if name in scores and Decimal(scores[name]["mae"]) < Decimal(scores[best]["mae"]):
            best = name
    if best != base and Decimal(scores[best]["mae"]) > Decimal(scores[base]["mae"]) * Decimal(
        str(1 - BEAT)
    ):
        best = base  # not clearly better than the plain baseline
    actuals = tuple(float(y[i]) for i in sorted(origins))
    return Selection(best, base, scores, tuple(errs[best]), actuals, tuple(sorted(origins)))
