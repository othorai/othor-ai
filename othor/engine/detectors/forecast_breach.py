# SPDX-License-Identifier: Apache-2.0
"""Forecast breach (docs/04 §3, detector 3; M7): a complete period against the forecast stored
before it (never a refit), and a goal's projection against its target.

- **Level:** each recent complete period with a forecast of record (the latest made before the
  period started, from the run's context). The test is two-sided on the forecast's predictive
  distribution (normal, sd from the 80% band); money is the distance outside the band. A
  forecast stored without a band (under 8 weeks of history) isn't tested. Weekly and monthly
  breaches go through the same FDR as every other test, then the known-pattern windows (a
  Diwali week, a plant shutdown).
- **Goal:** a fiscal-year projection (or a value goal's forecast for its month) that misses the
  target by more than the materiality floor; money is the shortfall when the goal is in ₹.

Coverage: a company starts with no stored forecasts; Forecast breach starts as periods complete
(first forecasts on the company's first run), so it runs partly until then.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from scipy import stats

from othor.engine.detectors import common
from othor.engine.detectors.base import Context, Coverage, Result, Spec, dec, pval, register
from othor.engine.forecast.ets import LEVEL, next_periods
from othor.engine.periods import year_to

NAME = "forecast_breach"
# 1: a level outside its band puts the distance outside at risk, either way; 2 (Business Model
# 2.8, 0.40): read by the number's good direction: outside the band the good way is good news
# with no money; a watched number has no money; for a range, only the part outside the owner's
# range is at risk (inside it, nothing); 3 (#387): above, below or inside the owner's range is
# read from the level itself, so a number with no money attached is no longer called inside it.
# A run replays as the version it was made with
VERSION = "3"
Z80 = float(stats.norm.ppf(0.5 + LEVEL / 2))


def _actual(ctx: Context, metric: str, grain: str, period: dt.date) -> float | None:
    s = ctx.series.get(metric, grain)
    if s is None:
        return None
    for p, v in zip(s.periods, s.values, strict=True):
        if p == period and v == v:
            return float(v)
    return None


def _per_unit(ctx: Context, metric: str, grain: str, period: dt.date) -> tuple[float, str] | None:
    """₹ per unit of a non-₹ metric (metres dispatched → line revenue per metre), from its
    declared `at_stake` metric over the 13 periods before the one tested."""
    proxy = (ctx.metric(metric).get("at_stake") or {}).get("metric")
    a, b = ctx.series.get(metric, grain), ctx.series.get(proxy, grain) if proxy else None
    if a is None or b is None:
        return None
    va = {p: float(v) for p, v in zip(a.periods, a.values, strict=True) if v == v and p < period}
    vb = {p: float(v) for p, v in zip(b.periods, b.values, strict=True) if v == v and p < period}
    days = sorted(set(va) & set(vb))[-13:]
    units = sum(va[d] for d in days)
    if not days or units <= 0:
        return None
    return sum(vb[d] for d in days) / units, str(proxy)


def _result(ctx: Context, metric: str, grain: str, window: tuple[dt.date, dt.date]) -> Result:
    return Result(
        detector=NAME,
        version=ctx.version(NAME, VERSION),
        series=[f"{metric}|{grain}||"],
        metric=metric,
        breakdown="",
        breakdown_value=None,
        window=window,
        statistic=None,
        p_value=None,
        effect=None,
        strong=False,
        direction="none",
        money=None,
        money_basis="",
        family=common.family(ctx, metric),
    )


def _level(ctx: Context, r: dict[str, Any]) -> Result | None:
    metric, grain = r["metric"], r["grain"]
    period = dt.date.fromisoformat(r["period"])
    end = next_periods(period, grain, 1)[0] - dt.timedelta(days=1)
    actual = _actual(ctx, metric, grain, period)
    if actual is None or r.get("lower") is None or r.get("upper") is None:
        return None
    point, lo, hi = float(r["point"]), float(r["lower"]), float(r["upper"])
    sd = (hi - lo) / (2 * Z80) if hi > lo else 0.0
    res = _result(ctx, metric, grain, (period, end))
    res.reconstructed_only = bool(r.get("reconstructed"))
    if sd <= 0:
        res.eligible, res.reason = False, "no band"
        return res
    z = (actual - point) / sd
    outside = lo - actual if actual < lo else actual - hi if actual > hi else 0.0
    res.statistic, res.effect = dec(z), dec((actual - point) / point if point else None)
    res.p_value = pval(float(2 * stats.norm.sf(abs(z))))
    res.direction = "up" if actual > point else "down"
    res.strong = outside > (hi - lo) / 2
    unit = ctx.metric(metric).get("unit")
    v = ctx.version(NAME, VERSION)
    setting = common.direction(ctx, metric) if v.isdigit() and int(v) >= 2 else None
    if setting is not None and setting["way"] == "range":
        lo_r, hi_r = setting["low"], setting["high"]
        outside = common.outside(actual, lo_r, hi_r)
    if unit == "inr" and outside > 0:
        res.money = dec(outside, places=Decimal("0.01"))
        res.money_basis = (
            f"{metric} {grain} of {period.isoformat()} outside its 80% band by the amount shown"
        )
    elif outside > 0:
        per = _per_unit(ctx, metric, grain, period)
        if per is not None:
            res.money = dec(outside * per[0], places=Decimal("0.01"))
            res.money_basis = (
                f"{metric} outside its 80% band × {per[1]} per unit over the 13 periods before"
            )
    res.slots = {
        "grain": grain,
        "period": period.isoformat(),
        "actual": dec(actual),
        "point": r["point"],
        "lower": r["lower"],
        "upper": r["upper"],
        "share": dec((actual - point) / point if point else 0),
        "forecast_as_of": r["as_of"],
        "method": r.get("method", ""),
        "unit": unit or "",
    }
    if setting is not None:
        _read(res, setting, actual, by_level=int(v) >= 3)
    if not outside:
        res.reason = (
            "inside its range" if setting and setting["way"] == "range" else "inside its band"
        )
    return res


def _read(res: Result, d: dict[str, Any], actual: float, by_level: bool) -> None:
    """A level outside its band read by the number's good direction (version 2). `by_level`
    (version 3): a range is left when the level is outside it, money or not."""
    params: dict[str, Any] = {"good_when": d["way"], "good_when_from": d["from"]}
    way = res.direction
    if d["way"] == "range":
        params |= {"good_low": dec(d["low"]), "good_high": dec(d["high"])}
        res.slots["good_low"], res.slots["good_high"] = dec(d["low"]), dec(d["high"])
        left = (
            common.outside(actual, d["low"], d["high"]) > 0 if by_level else res.money is not None
        )
        if left:
            res.slots["outside_range"] = "above" if actual > d["high"] else "below"
            params["at_risk_direction"] = f"bad: {res.slots['outside_range']} its range"
            if res.money is not None:
                res.money_basis = f"{res.money_basis}; only the part outside its range"
        else:
            params["at_risk_direction"] = "inside its range"
    elif d["way"] == "watch" or way == d["way"]:
        good = d["way"] != "watch"
        params["at_risk_direction"] = (
            f"good: {way}, as {common.said(d)} wants"
            if good
            else f"watched: {way}, by {common.said(d)}"
        )
        if res.money is not None:
            params["moved_money"] = res.money
        res.money, res.money_basis = None, ""
        res.slots["good_news" if good else "watch"] = True
    else:
        params["at_risk_direction"] = f"bad: {way}, against {common.said(d)}"
    res.params = {**res.params, **params}


def _goal(ctx: Context, g: dict[str, Any]) -> Result | None:
    by = dt.date.fromisoformat(g["by"])
    res = _result(ctx, g["metric"], "month", (year_to(by), by))
    res.series = [f"goal|{g['key']}"]
    res.family = f"goal:{g['key']}"
    short = Decimal(g["short_by"])
    projection = Decimal(g["projection"])
    res.slots = {
        "goal": g["key"],
        "name": g.get("name", ""),
        "target": g["target"],
        "projection": g["projection"],
        "to_date": g.get("to_date"),
        "lower": g.get("lower"),
        "upper": g.get("upper"),
        "short_by": g["short_by"],
        "by": g["by"],
        "direction": g.get("direction", "at_least"),
        "kind": "goal",
    }
    res.direction = "down" if g.get("direction", "at_least") == "at_least" else "up"
    if g.get("lower") is None or g.get("upper") is None:
        res.eligible, res.reason = False, "no band"
        return res
    sd = (Decimal(g["upper"]) - Decimal(g["lower"])) / Decimal(str(2 * Z80))
    z = float(short / sd) if sd > 0 else 0.0
    res.statistic = dec(z)
    res.p_value = pval(float(stats.norm.sf(z)) if short > 0 else 1.0)
    res.strong = short > (Decimal(g["upper"]) - Decimal(g["lower"])) / 2
    unit = ctx.metric(g["metric"]).get("unit")
    if unit == "inr" and short > 0:
        res.money = dec(float(short), places=Decimal("0.01"))
        res.money_basis = (
            f"the target minus the projected fiscal-year total ({dec(float(projection))})"
        )
    if short <= 0:
        res.reason = "on track"
    return res


def run(ctx: Context) -> tuple[list[Result], Coverage]:
    fc = ctx.forecasts or {}
    record = fc.get("of_record") or []
    headline = list(ctx.spec.get("forecast", {}).get("headline", []))
    out: list[Result] = []
    for r in record:
        got = _level(ctx, r)
        if got is not None:
            out.append(got)
    for g in fc.get("goals") or []:
        got = _goal(ctx, g)
        if got is not None:
            out.append(got)
    tested = sorted({r.metric for r in out if r.eligible and r.series[0] != "goal"})
    notes: tuple[str, ...] = ()
    if not record:
        first = fc.get("first")
        notes = (
            "starts as periods complete"
            + (f" (first forecasts {dt.date.fromisoformat(first):%-d %b})" if first else ""),
        )
    status = (
        "could_not_run"
        if not out
        else ("ran" if headline and set(headline) <= set(tested) else "partly")
    )
    return out, Coverage(
        NAME,
        status,
        len(tested),
        len(headline),
        "forecasts",
        needs="forecast" if not out else None,
        notes=notes,
    )


register(Spec(NAME, VERSION, "Forecast breach", run, needs=("forecast",), enabled=True))
