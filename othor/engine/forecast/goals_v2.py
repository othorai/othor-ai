# SPDX-License-Identifier: Apache-2.0
"""The chance of hitting a goal (v0.19, M19.2), from the v2 forecast's distribution.

- A value goal (DSO under 45 by 31 Mar): the v2 forecast for the goal's month, read as a normal
  distribution with mean P50 and sd = (P90 - P10) / 2.563 (the 80% band is 2.563 sd wide).
- A fiscal-year total (₹60 Cr in FY27): the actuals so far plus the v2 monthly P50s to the goal
  date; the remaining months' sds are added (they're taken to move together: the cautious choice,
  never overconfident).
- Rounded to a whole percent, kept between 1% and 99%: never "certain".
Pure: no model, no clock.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from othor.engine.periods import year_to

WIDTH_SD = 2.563  # the 80% band (P10 to P90) is 2 × 1.2816 standard deviations wide

# how a yearly total adds up its forecast months: 1 (every month after the last actual), 2 (only
# the months of the goal's own year, #314). Sealed in a run's context, so replay adds them the same
GOAL_RULES = 2


def sealed_goal_rules(context: dict[str, Any] | None) -> int:
    """The goal rules a run's context names; one stored before it named them ran rules 1."""
    return int((context or {}).get("goal_rules") or 1)


def _month_after(d: dt.date) -> dt.date:
    return dt.date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def period_window(period: str, by: dt.date, last: dt.date | None) -> tuple[dt.date, dt.date] | None:
    """0.43 (#206): the month or quarter a period goal is tested on tonight, as (first month,
    last month), month starts: the month after the last complete one (or the quarter holding
    it, quarters ending with the goal's own month: Jan–Mar, Apr–Jun … for a 31 Mar goal). None
    once that month is past the goal's date. Pure."""
    cur = _month_after(last) if last is not None else None
    if cur is None or cur > by.replace(day=1):
        return None
    if period == "month":
        return cur, cur
    offset = (cur.month - by.month - 1) % 3  # months since the quarter began
    first_m = cur.month - offset
    first = dt.date(cur.year - (first_m < 1), (first_m - 1) % 12 + 1, 1)
    end = first
    for _ in range(2):
        end = _month_after(end)
    return first, end


def period_fields(period: str, first: dt.date, end: dt.date) -> dict[str, str]:
    """The entry's period keys (only on a period goal: other entries keep their shape)."""
    last_day = _month_after(end) - dt.timedelta(days=1)
    return {"period": period, "period_from": first.isoformat(), "period_to": last_day.isoformat()}


def _pct(p: float) -> int:
    return int(min(99, max(1, round(p * 100))))


def probability(mean: float, sd: float, target: float, direction: str) -> int:
    """P(the outcome lands on the goal's side of the target), in whole percent, 1-99."""
    from scipy import stats

    if sd <= 0:
        hit = mean >= target if direction == "at_least" else mean <= target
        return 99 if hit else 1
    below = float(stats.norm.cdf((target - mean) / sd))
    return _pct(1 - below if direction == "at_least" else below)


def _d(v: float) -> str:
    return str(Decimal(repr(float(v))).quantize(Decimal("0.01")))


def goals(
    spec: dict[str, Any],
    actuals: dict[str, list[tuple[dt.date, float]]],
    v2: dict[str, list[dict[str, Any]]],
    abstain: dict[str, str],
    rules: int = GOAL_RULES,
) -> list[dict[str, Any]]:
    """One entry per goal: its probability and projection, or why there is none. `actuals` and
    `v2` are by metric, at the month grain (v2 entries: period, p10, p50, p90)."""
    out = []
    for g in spec.get("forecast", {}).get("goals", []):
        metric = g.get("metric")
        by = dt.date.fromisoformat(str(g["by"]))
        target = float(Decimal(str(g["target"])))
        direction = g.get("direction", "at_least")
        base = {"key": g["key"], "metric": metric, "target": str(g["target"]), "by": g["by"]}
        why = abstain.get(f"{metric}|month")
        rows = {r["period"]: r for r in v2.get(metric, [])}
        if metric not in v2:  # forecast weekly only: no monthly forecast reaches the goal date
            out.append({**base, "probability": None, "why": "no_monthly_forecast"})
            continue
        if why:
            out.append({**base, "probability": None, "why": why})
            continue
        extra: dict[str, str] = {}
        if g.get("period") in ("month", "quarter"):
            last = max((p for p, _ in actuals.get(metric, [])), default=None)
            win = period_window(str(g["period"]), by, last)
            if win is None:
                out.append({**base, "probability": None, "why": "period_over"})
                continue
            first, end = win
            extra = period_fields(str(g["period"]), first, end)
            done = [(p, v) for p, v in actuals.get(metric, []) if first <= p <= end]
            ahead = [
                r
                for k, r in sorted(rows.items())
                if first.isoformat() <= k <= end.isoformat()
                and (last is None or k > last.isoformat())
            ]
            if not ahead or any(r["p10"] is None for r in ahead):
                out.append({**base, **extra, "probability": None, "why": "no_band"})
                continue
            to_date = sum(v for _, v in done) if done else None
            mean = (to_date or 0.0) + sum(float(r["p50"]) for r in ahead)
            sd = sum((float(r["p90"]) - float(r["p10"])) / WIDTH_SD for r in ahead)
            p10, p90 = mean - 1.2816 * sd, mean + 1.2816 * sd
        elif g.get("aggregate") == "fiscal_year_total":
            start = year_to(by)
            done = [(p, v) for p, v in actuals.get(metric, []) if start <= p <= by]
            to_date = sum(v for _, v in done)
            last = max((p for p, _ in done), default=None)
            ahead = [
                r
                for k, r in sorted(rows.items())
                if (rules < 2 or start.isoformat() <= k)
                and k <= by.isoformat()
                and (last is None or k > last.isoformat())
            ]
            if not ahead or any(r["p10"] is None for r in ahead):
                out.append({**base, "probability": None, "why": "no_band"})
                continue
            mean = to_date + sum(float(r["p50"]) for r in ahead)
            sd = sum((float(r["p90"]) - float(r["p10"])) / WIDTH_SD for r in ahead)
            p10, p90 = mean - 1.2816 * sd, mean + 1.2816 * sd
        else:
            r = rows.get(by.replace(day=1).isoformat())
            if r is None or r["p10"] is None:
                out.append({**base, "probability": None, "why": "no_band"})
                continue
            mean, to_date = float(r["p50"]), None
            p10, p90 = float(r["p10"]), float(r["p90"])
            sd = (p90 - p10) / WIDTH_SD
        short = target - mean if direction == "at_least" else mean - target
        out.append(
            {
                **base,
                **extra,
                "direction": direction,
                "probability": probability(mean, sd, target, direction),
                "projection": _d(mean),
                "p10": _d(p10),
                "p90": _d(p90),
                "to_date": None if to_date is None else _d(to_date),
                "short_by": _d(short),
            }
        )
    return out


ON_TRACK = 80  # % likely or more: on track; OFF_TRACK or less: off track; between: at risk
OFF_TRACK = 20


def tone(g: Mapping[str, Any]) -> str:
    """Where a projected goal stands: `ok`, `risk` or `off`. The one rule behind every page's
    goal tag and a suggestion's "(off track)" (#543): the chance of reaching it when there is
    one, else its likely range against the target, else whether the projection reaches it."""
    if g.get("probability") is not None:
        p = int(g["probability"])
        return "ok" if p >= ON_TRACK else "off" if p <= OFF_TRACK else "risk"
    if g.get("lower") is not None and g.get("upper") is not None:
        lo, hi, t = (Decimal(str(g[k])) for k in ("lower", "upper", "target"))
        miss = hi < t if g.get("direction", "at_least") == "at_least" else lo > t
        return "off" if miss else "risk" if lo <= t <= hi else "ok"
    return "ok" if g.get("on_track") else "off"


def shown(forecasts: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The goal forecasts a page shows, from a run's forecasts.json: the one source the brief
    reads (`goals_shown`), else (a run before 21 Nov) the forecast of record. Every page that
    states a goal's forecast reads this, so none says another thing (#170)."""
    d = forecasts or {}
    return list(d.get("goals_shown") or d.get("goals") or [])


def one_source(v1: list[dict[str, Any]], v2: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The run's goal entries with the v2 forecast's projection, range and likelihood (21 Nov
    2026: the tile, the goal row and What's ahead said three things from two forecasts). A goal
    v2 can't call (too wide, too little history) keeps its entry as it was."""
    by_key = {g["key"]: g for g in v2 if g.get("probability") is not None}
    out = []
    for g in v1:
        n = by_key.get(g["key"])
        if n is None:
            out.append(g)
            continue
        out.append(
            {
                **g,
                "projection": n["projection"],
                "lower": n["p10"],
                "upper": n["p90"],
                "to_date": n.get("to_date", g.get("to_date")),
                "short_by": n["short_by"],
                "probability": n["probability"],
                "on_track": n["probability"] >= ON_TRACK,
            }
        )
    return out
