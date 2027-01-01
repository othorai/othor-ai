# SPDX-License-Identifier: Apache-2.0
"""Helpers the detectors share: which series to test, families, money at stake."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

import numpy as np

from othor.engine.detectors.base import Context, Series

LOW_CARDINALITY = 10  # breakdowns tested value by value (regions, plants, segments, banks)
RECENT_WEEKS = 13  # a change older than a quarter isn't "open" (P2 is 11 weeks old on 1 Nov)


def family(ctx: Context, metric: str) -> str:
    """Metrics of one family (net revenue and its components; dispatch time and its spread) give
    one finding, not one per metric. A derived metric without a family of its own belongs to
    its components' family when they share one (average order value → orders)."""
    m = ctx.metric(metric)
    if m.get("family"):
        return str(m["family"])
    fams = {ctx.metric(c).get("family") for c in m.get("components") or []}
    if len(fams) == 1 and None not in fams:
        return str(fams.pop())
    for f, members in _families(ctx).items():
        if metric in members:
            return f
    return metric


def _families(ctx: Context) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for k, m in ctx.spec.get("metrics", {}).items():
        if m.get("family"):
            out.setdefault(str(m["family"]), set()).add(k)
    return out


def masked(ctx: Context, s: Series) -> np.ndarray:
    """The series' values with known-pattern windows (shutdowns, festivals, quarter-ends) for its
    metric, plant or entity masked out (NaN): expected variation never builds a baseline step."""
    from othor.engine.detect import pattern_applies, windows

    x = s.values.copy()
    if not len(s.periods):
        return x
    years = range(s.periods[0].year - 1, s.periods[-1].year + 1)
    span = {"week": 6, "month": 30, "day": 0}.get(s.grain, 0)
    for p in ctx.spec.get("suppressions", []):
        if not p.get("confirmed", True) or not pattern_applies(
            ctx, p, s.metric, s.breakdown_value, []
        ):
            continue
        for a, b in windows(p, years):
            for i, d in enumerate(s.periods):
                if a <= d + dt.timedelta(days=span) and d <= b:
                    x[i] = np.nan
    return x


def unit(ctx: Context, metric: str) -> str:
    return str(ctx.metric(metric).get("unit") or "inr")


def is_snapshot(ctx: Context, metric: str) -> bool:
    m = ctx.metric(metric)
    if m.get("kind") == "snapshot":
        return True
    comps = m.get("components") or []
    return bool(comps) and all(ctx.metric(c).get("kind") == "snapshot" for c in comps)


def is_average(ctx: Context, metric: str) -> bool:
    """A ₹ number that is ₹ per something (average order value: order value ÷ orders): a derived
    ₹ number with a part that isn't ₹. Its step is a step per order, never ₹ that flows each week,
    so it is never multiplied by the weeks it held (#397, changepoint 10)."""
    m = ctx.metric(metric)
    if m.get("type") != "derived" or unit(ctx, metric) != "inr":
        return False
    return any(unit(ctx, str(c)) != "inr" for c in m.get("components") or [])


def adds_up(ctx: Context, metric: str, query: str) -> bool:
    """A flow whose missing row means 0: a sum or a count, or a derived number that only adds and
    subtracts such flows. A row is absent only when every part's is, so the result is 0. An
    average, or a formula that divides, has no value there. `query` is the derived number's
    compiled query to read (`month:region`)."""
    m = ctx.metric(metric)
    if is_snapshot(ctx, metric):
        return False
    if m.get("type") != "derived":
        return m.get("agg") in ("sum", "count")
    comps = [str(c) for c in m.get("components") or []]
    sql = str((m.get("queries") or {}).get(query) or "")
    if not comps or not sql or "/" in sql:
        return False
    return all(adds_up(ctx, c, query) for c in comps)


def low_card_breakdowns(ctx: Context, metric: str, grain: str) -> list[str]:
    out = []
    for b in ctx.series.breakdowns(metric, grain):
        if ctx.spec.get("breakdowns", {}).get(b, {}).get("entity"):
            continue  # entities (customers) are Missing records' and Concentration's
        if len(ctx.series.values_of(metric, grain, b)) <= LOW_CARDINALITY:
            out.append(b)
    return out


def candidates(ctx: Context, grain: str) -> list[Series]:
    """Totals and low-cardinality breakdown values of every active metric at a grain."""
    out: list[Series] = []
    for metric in ctx.active_metrics():
        s = ctx.series.get(metric, grain)
        if s is not None:
            out.append(s)
        for b in low_card_breakdowns(ctx, metric, grain):
            out += ctx.series.values_of(metric, grain, b)
    return out


def inr_component(ctx: Context, metric: str, *, in_formula_order: bool = True) -> str | None:
    """For a ratio or share, the ₹ metric its money comes from: the first ₹ part in the formula's
    own order (its numerator for a share). #289 (0.48): the compiled `components` are sorted by
    name, so the first ₹ one there was the denominator whenever it sorted first (the share of
    receivables over 60 days took its money from all open receivables); `in_formula_order` False
    keeps that for a run made before (changepoint up to 7)."""
    if unit(ctx, metric) == "inr":
        return metric
    m = ctx.metric(metric)
    parts = [str(c) for c in m.get("components") or []]
    if in_formula_order:
        parts = formula_order(m) or parts
    for c in parts:
        if unit(ctx, c) == "inr":
            return c
    return None


_CTE_METRIC = re.compile(r"\"metric\" = '([^']+)'")
_VALUE_REF = re.compile(r'"(c\d+)"\."value"')


def formula_order(m: dict[str, Any]) -> list[str]:
    """A derived number's parts in its formula's own order, read from its compiled query for the
    whole number (each part a CTE `cN` over the series of one metric; the formula is the value's
    expression, after any null checks: `ELSE (…) END AS "value"`). Empty when the query can't be
    read so (a top-N share, a hand-written query): the caller keeps the compiled order."""
    queries = m.get("queries") or {}
    sql = next((str(q) for k, q in sorted(queries.items()) if str(k).endswith(":")), "")
    if not sql:
        return []
    names: dict[str, str] = {}
    for alias, body in re.findall(r"\b(c\d+) AS \((.*?)\n\)", sql, flags=re.S):
        got = _CTE_METRIC.search(body)
        if got:
            names[alias] = got.group(1)
    head = sql.rsplit('AS "value"', 1)[0] if 'AS "value"' in sql else ""
    expr = head.rsplit("ELSE", 1)[-1] if "ELSE" in head else head
    out: list[str] = []
    for alias in _VALUE_REF.findall(expr):
        name = names.get(alias)
        if name and name not in out:
            out.append(name)
    return out


def at_stake(
    ctx: Context, s: Series, start: dt.date, end: dt.date
) -> tuple[float | None, str | None]:
    """₹ flowing through what the series measures, over [start, end): the metric's own value for
    a ₹ flow, else its declared `at_stake` metric (e.g. dispatch time → line revenue) for the same
    breakdown value. Returns (money, the ₹ metric used)."""
    proxy = ctx.metric(s.metric).get("at_stake") or {}
    target = proxy.get("metric") or (s.metric if unit(ctx, s.metric) == "inr" else None)
    if target is None:
        return None, None
    for grain in ("day", "week", "month"):
        t = ctx.series.get(target, grain, s.breakdown, s.breakdown_value)
        if t is None:
            continue
        v = [x for p, x in zip(t.periods, t.values, strict=True) if start <= p < end]
        v = [x for x in v if np.isfinite(x)]
        if v:
            return float(np.sum(v)), str(target)
    return None, None


# #138 (owner, 25 Nov 2026): a change in a number with no ₹ of its own puts at risk the share of
# its linked ₹ that the size of the move says, never more than this share of it
MAX_AT_RISK = 0.5
SHARE_UNITS = ("percent", "ratio")


# #539 (owner, 29 Dec 2026): the smallest step in a duration that puts linked ₹ at risk, in the
# number's own unit: half a day, half an hour. A step only; a spread's change is smaller by nature
LEAST_STEP = {"days": 0.5, "hours": 0.5}


def too_small(unit: str, before: float, after: float) -> str | None:
    """The least step of a duration ("0.5"), when the step from `before` to `after` is under it;
    None for a step at least that large and for every other unit."""
    least = LEAST_STEP.get(unit)
    return str(least) if least is not None and abs(after - before) < least else None


def spread_level(ctx: Context, s: Series, periods: list[dt.date]) -> float | None:
    """The level a spread is read against (changepoint 11): the mean, over `periods`, of the
    number whose standard deviation `s` is (its family's own number, same unit and breakdown
    value). None when `s` isn't a spread or that number has no positive level there."""
    m = ctx.metric(s.metric)
    base = m.get("family")
    if m.get("agg") != "stddev" or not base or base == s.metric:
        return None
    if unit(ctx, str(base)) != unit(ctx, s.metric):
        return None
    of = ctx.series.get(str(base), s.grain, s.breakdown, s.breakdown_value)
    if of is None:
        return None
    want = set(periods)
    v = [x for p, x in zip(of.periods, of.values, strict=True) if p in want and np.isfinite(x)]
    level = float(np.mean(v)) if v else 0.0
    return level if level > 0 else None


def at_risk_fraction(unit: str, before: float, after: float) -> tuple[float | None, str]:
    """The share of the linked ₹ a move from `before` to `after` puts at risk, uncapped, and how
    it was read: a share of a whole (a percent or ratio with both levels inside 0–1) moves in
    points of the whole ("share": 3.2% → 3.8% is 0.6% of the linked ₹); anything else (a count,
    metres, a duration, a ratio over 1) by its move as a share of where it was ("relative":
    1,000 → 800 orders is 20%). From a level of 0 there is no share to read: None, the money
    can't be sized (owner, 25 Nov 2026)."""
    move = abs(after - before)
    if unit in SHARE_UNITS and 0 <= before <= 1 and 0 <= after <= 1:
        return move, "share"
    if before == 0:
        return (None if move > 0 else 0.0), "relative"
    return move / abs(before), "relative"


def spec_goals(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The goals of a compiled spec, where the compiler writes them (`forecast.goals`)."""
    return list((spec.get("forecast") or {}).get("goals") or [])


def good_direction(
    ctx: Context, metric: str, goals: list[dict[str, Any]] | None = None
) -> tuple[str, list[str]] | None:
    """The way the owner wants `metric` to move, where it is known: its goals' direction (at
    least: up; at most: down) and the goals' keys, when every goal on it agrees; else None. (No
    metric carries a direction setting of its own yet.) `goals`: the spec's (`spec_goals`)
    unless given."""
    goals = [
        g for g in (spec_goals(ctx.spec) if goals is None else goals) if g.get("metric") == metric
    ]
    ways = {"up" if g.get("direction", "at_least") == "at_least" else "down" for g in goals}
    if len(ways) != 1:
        return None
    return ways.pop(), sorted(str(g.get("key") or "") for g in goals)


def direction(
    ctx: Context, metric: str, goals: list[dict[str, Any]] | None = None
) -> dict[str, Any] | None:
    """The way the owner wants `metric` to move (Business Model 2.8, 0.40): its goals' way when
    every goal on it agrees ({way, from: "goal", keys}), else its own `good_when` setting
    ({way, from: "setting"}, with `low` and `high` floats for a range); None when neither (the
    night reads the move as before). A range on a ₹, count or metres flow is not read: its
    level depends on the period's length."""
    from othor.ontology.good_direction import of_metric

    g = good_direction(ctx, metric, goals)
    if g is not None:
        return {"way": g[0], "from": "goal", "keys": g[1]}
    own = of_metric(ctx.metric(metric))
    if own is None:
        return None
    if own["way"] == "range":
        return {
            "way": "range",
            "from": "setting",
            "low": float(own["low"]),
            "high": float(own["high"]),
        }
    return {"way": own["way"], "from": "setting"}


def said(d: dict[str, Any]) -> str:
    """Where a direction came from, for provenance: "the goal g1" or "its setting"."""
    if d["from"] == "goal":
        return f"the goal {', '.join(d['keys'])}"
    return "its good-direction setting"


def capped(fraction: float) -> float:
    return min(fraction, MAX_AT_RISK)


def share_text(fraction: float) -> str:
    """'0.6%', '23.4%', '50%': one decimal, a whole number without it."""
    from decimal import Decimal

    t = str((Decimal(str(fraction)) * 100).quantize(Decimal("0.1")))
    return (t[:-2] if t.endswith(".0") else t) + "%"


def at_stake_of_change(
    ctx: Context,
    s: Series,
    start: dt.date,
    end: dt.date,
    before: float,
    after: float,
    *,
    scaled: bool = True,
    goals: list[dict[str, Any]] | None = None,
    measure: str | None = None,
    setting: dict[str, Any] | None = None,
) -> tuple[float | None, str, dict[str, Any]]:
    """The ₹ a change in a non-₹ number puts at risk, over [start, end): its linked `at_stake` ₹
    (`at_stake`) times the share the move says (`at_risk_fraction`), capped at MAX_AT_RISK; with
    its basis and the parameters provenance shows (the linked ₹, the scaling and the cap). A move
    the way the number's goals want puts none at risk; a move from 0 can't be sized (None, with
    `at_risk_scaling` "from_zero"; owner, 25 Nov 2026). Not `scaled` (changepoint version 2, runs
    made before #138): the linked ₹ in full, whatever the direction. `goals`: the goals the
    direction is read from, the spec's unless given (changepoint 3 gives the list it read, #152).

    `measure` (#158): what `before` → `after` stands for when it isn't the level's own move:
    "spread" (rising variance 3: the usual level → that level plus the extra spread; wider is
    never a good direction, so goals aren't read) or "outside_usual_range" (a stock's step,
    changepoint 4: from where it was by how far it went outside its usual range). Recorded as
    `at_risk_measure`; None (a move) records nothing, as before.

    `setting` (changepoint 5, forecast breach 2; 0.40): the number's good direction
    (`direction`), read instead of the goals alone (`_by_setting`)."""
    from othor.engine.detectors.base import PAISA, dec

    got, target = at_stake(ctx, s, start, end)
    if got is None or target is None:
        return None, "", {}
    since = f"{s.label()} since {start.isoformat()}"
    if not scaled:
        return got, f"{target} at risk for {since}", {}
    params: dict[str, Any] = {"linked_metric": target, "linked_money": dec(got, places=PAISA)}
    if measure is not None:
        params["at_risk_measure"] = measure
    way = "up" if after > before else "down"
    if setting is not None and measure != "spread":
        return _by_setting(ctx, s, setting, before, after, got, target, since, params)
    good = None if measure == "spread" else good_direction(ctx, s.metric, goals)
    if good is not None and after != before:
        keys = ", ".join(good[1])
        if way == good[0]:
            params["at_risk_direction"] = f"good: {way}, as the goal {keys} wants"
            return None, "", params
        params["at_risk_direction"] = f"bad: {way}, against the goal {keys}"
    raw, how = at_risk_fraction(unit(ctx, s.metric), before, after)
    if raw is None:
        params["at_risk_scaling"] = "from_zero"
        return None, f"the money at risk can't be sized: {s.label()} started from 0", params
    used = capped(raw)
    params |= {
        "at_risk_scaling": how,
        "at_risk_fraction": dec(raw),
        "at_risk_cap": str(MAX_AT_RISK),
        "at_risk_fraction_used": dec(used),
    }
    return got * used, f"{share_text(used)} of {target} at risk for {since}", params


def _sized(
    ctx: Context,
    s: Series,
    before: float,
    after: float,
    got: float,
    target: str,
    since: str,
    params: dict[str, Any],
) -> tuple[float | None, str, dict[str, Any], float | None]:
    """The share of the linked ₹ a move puts at risk, capped (as `at_stake_of_change`), and the
    amount itself again; None when it started from 0."""
    from othor.engine.detectors.base import dec

    raw, how = at_risk_fraction(unit(ctx, s.metric), before, after)
    if raw is None:
        params["at_risk_scaling"] = "from_zero"
        return None, f"the money at risk can't be sized: {s.label()} started from 0", params, None
    used = capped(raw)
    params |= {
        "at_risk_scaling": how,
        "at_risk_fraction": dec(raw),
        "at_risk_cap": str(MAX_AT_RISK),
        "at_risk_fraction_used": dec(used),
    }
    return got * used, f"{share_text(used)} of {target} at risk for {since}", params, got * used


def moved(params: dict[str, Any], amount: float | None) -> None:
    """Good news and a watched move keep what the move would have put at risk, only to clear
    the materiality floor (`detect._gate`): never shown, never ranked."""
    from othor.engine.detectors.base import PAISA, dec

    if amount is not None:
        params["moved_money"] = dec(amount, places=PAISA)


def _by_setting(
    ctx: Context,
    s: Series,
    d: dict[str, Any],
    before: float,
    after: float,
    got: float,
    target: str,
    since: str,
    params: dict[str, Any],
) -> tuple[float | None, str, dict[str, Any]]:
    """A move read by the number's good direction (0.40):

    - up or down: the good way puts nothing at risk and is good news; the other way, as before;
    - a range: leaving it puts at risk only the part outside it (from the edge it crossed);
      coming back inside it is good news; a move inside it is nothing;
    - just watch: nothing at risk, no good or bad."""
    from othor.engine.detectors.base import dec

    way = "up" if after > before else "down"
    params["good_when"] = d["way"]
    params["good_when_from"] = d["from"]
    if after == before:
        return _sized(ctx, s, before, after, got, target, since, params)[:3]
    if d["way"] == "watch":
        params["at_risk_direction"] = f"watched: {way}, by {said(d)}"
        moved(params, _sized(ctx, s, before, after, got, target, since, {})[3])
        return None, "", params
    if d["way"] in ("up", "down"):
        if way == d["way"]:
            params["at_risk_direction"] = f"good: {way}, as {said(d)} wants"
            moved(params, _sized(ctx, s, before, after, got, target, since, {})[3])
            return None, "", params
        params["at_risk_direction"] = f"bad: {way}, against {said(d)}"
        return _sized(ctx, s, before, after, got, target, since, params)[:3]
    lo, hi = d["low"], d["high"]
    params |= {"good_low": dec(lo), "good_high": dec(hi)}
    if outside(after, lo, hi) > 0:
        edge = hi if after > hi else lo
        params["at_risk_direction"] = f"bad: {'above' if after > hi else 'below'} its range"
        params["at_risk_measure"] = "outside_its_range"
        return _sized(ctx, s, edge, after, got, target, since, params)[:3]
    if outside(before, lo, hi) > 0:
        params["at_risk_direction"] = "good: back inside its range"
        edge = hi if before > hi else lo
        moved(params, _sized(ctx, s, before, edge, got, target, since, {})[3])
        return None, "", params
    params["at_risk_direction"] = "inside its range"
    return None, "", params


def usual_range(values: Any) -> tuple[float, float]:
    """The usual range of a level before a change (#158): its mean ± 2 standard deviations
    (n − 1)."""
    v = np.asarray(values, dtype=float)
    mean = float(np.mean(v))
    sd = float(np.std(v, ddof=1)) if len(v) > 1 else 0.0
    return mean - 2 * sd, mean + 2 * sd


def outside(level: float, low: float, high: float) -> float:
    """How far `level` sits outside [low, high] (#158): 0 inside it."""
    return max(low - level, level - high, 0.0)


def weeks_between(a: dt.date, b: dt.date) -> int:
    return max(0, (b - a).days // 7)


def config_num(cfg: dict[str, Any], key: str, default: float) -> float:
    v = cfg.get(key, default)
    return float(v) if v is not None else default


def percentile(values: Any, q: float) -> float:
    """The q-quantile by linear interpolation between closest ranks (Hyndman & Fan type 7, the
    numpy default), written out so the value never depends on a library version (docs/04).
    Sorted values x, h = (n − 1)·q; result = x[⌊h⌋] + (h − ⌊h⌋)·(x[⌊h⌋+1] − x[⌊h⌋])."""
    xs = sorted(float(v) for v in values)
    if not xs:
        raise ValueError("percentile of no values")
    h = (len(xs) - 1) * q
    lo = int(h)
    if lo + 1 >= len(xs):
        return xs[-1]
    return xs[lo] + (h - lo) * (xs[lo + 1] - xs[lo])
