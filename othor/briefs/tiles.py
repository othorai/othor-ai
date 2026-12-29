# SPDX-License-Identifier: Apache-2.0
"""Headline tiles (docs/04 §8, decided 5 Nov 2026). Pure: the same points give the same tile.

- The value of the last complete period: the metric's own grain; a daily flow at the week.
- One comparison, named so a reader never confuses them:
  1. **band:** the forecast of record for that period ("in band", "−1% vs band"), measured
     from the nearest band edge;
  2. **goal:** a goal on the metric ("on track for 45 · vs target", "target 42 · vs target");
  3. **period:** against the period before ("+4% vs Sep"; under 0.5% is "no change vs Sep");
  - before 8 weeks of history and with no band: "3 days of history · trend and band from
    24 Dec" (10j).
- A stale source: "as of Fri" (10l).
- A sparkline ChartSpec of the last 12 periods, with the band where forecasts of record exist.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from othor.briefs import values
from othor.charts.spec import Band, ChartSpec, Period, Series
from othor.core import fmt
from othor.core.numbers import N
from othor.engine.finding_charts import dump
from othor.engine.forecast.ets import BAND_WEEKS
from othor.engine.store import Point

SPARK = 12
# a tile inside its usual range, as figure style 11 says it and as a run sealed before did
IN_RANGE = ("within its usual range", "in band")
NO_CHANGE = Decimal("0.005")


def grain(m: dict[str, Any]) -> str:
    own = str(m.get("grain") or "month")
    return "week" if own == "day" and m.get("kind", "flow") == "flow" else own


def _label(name: str, g: str, period: dt.date) -> str:
    if g == "month":
        return f"{name} · {period:%b}"
    if g == "week":
        return f"{name} · week of {fmt.day_month(period)}"
    return name


def _when(g: str, period: dt.date) -> str:
    if g == "month":
        return f"{period:%b}"
    if g == "week":
        return f"week of {fmt.day_month(period)}"
    return fmt.day_month(period)


def last_n(name: str, g: str, s: list[tuple[dt.date, Any]]) -> str:
    """A number's chart in words, its periods and the last one by the one date formatter:
    "Overdue amount, last 12 days to 11 Oct" (#362: the Business Model page's chart said
    "to 2026-10-11"; the brief tile and the page now say it one way)."""
    return f"{name}, last {len(s)} {g}s to {_when(g, s[-1][0])}"


def chart_said(name: str, g: str, s: list[tuple[dt.date, Any]], last: str) -> str:
    """A number's chart in words with its last value (#470, figure style 21): "Net revenue each
    month, 12 months to Oct; Oct: ₹4.62 Cr", never "last 12 months to Oct: ₹4.62 Cr", which
    reads as the 12 months' total. A run sealed before keeps its words."""
    if not values.style_at_least(21):
        return f"{last_n(name, g, s)}: {last}"
    each = {"day": "day", "week": "week", "month": "month"}.get(g, g)
    n = len(s)
    when = _when(g, s[-1][0])
    if g == "day" and (s[-1][0] - s[0][0]).days + 1 != n:
        # a daily number read on some days only: its readings, never "last 12 days" over months
        first = _when(g, s[0][0])
        return f"{name}, {n} readings from {first} to {when}; {when}: {last}"
    return f"{name} each {each}, {n} {each}{'' if n == 1 else 's'} to {when}; {when}: {last}"


def _end(g: str, period: dt.date) -> dt.date:
    if g == "month":
        return (period.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(1)
    if g == "week":
        return period + dt.timedelta(days=6)
    return period


def _pct(d: Decimal) -> str:
    return N.show(N.percent(abs(d)))


def _gap(unit: str | None, a: Decimal, b: Decimal) -> str | None:
    """How far `b` is from `a`, unsigned, in the words a tile writes: a share in points ('2
    points', figure style 9, the one formatter), every other number in percent of `a` ('4%')."""
    if values.style_at_least(9) and fmt.is_share(unit, a, b):
        return values.points(b - a, sign=False)
    return _pct((b - a) / abs(a)) if a else None


def _none(s: str | None) -> bool:
    return s is None or s in (_pct(Decimal(0)), "0 points")


def range_words(gap: str, side: str, *, short: bool = False) -> str:
    """Where a tile sits outside its usual range, the one place that words it: "34% above its
    usual range", or short, for a second number in one sentence (brief rules 19, owner 20 Dec
    2026): "1.9 points below". The same figure either way; the long side a `{word:…}` token,
    the short one text (`values.bare_word`: "above" alone would be marked in every sentence)."""
    if short:
        return f"{gap} {values.bare_word(f'usual.{side}.short')}"
    return f"{gap} {values.word(f'usual.{side}')}"


def _outside(text: str, gap: str, side: str) -> dict[str, Any]:
    """A band comparison outside the range; from brief rules 19 it also keeps its short words
    for the line under the headline (an issue made before keeps its bytes)."""
    from othor.briefs import rules

    comp: dict[str, Any] = {"kind": "band", "text": text}
    if rules.at_least(19) and values.style_at_least(11):
        comp["short"] = range_words(gap, side, short=True)
    return comp


def _series(points: list[Point], metric: str, g: str) -> list[tuple[dt.date, Decimal]]:
    out = [
        (p.period, p.value)
        for p in points
        if p.metric == metric
        and p.grain == g
        and p.breakdown == ""
        and p.complete
        and p.value is not None
    ]
    return sorted(out)


def _role(spec: dict[str, Any], metric: str, way: str, value: Decimal) -> str:
    """A tile outside its band (rules 3, 0.40): red ("negative") only the bad way for the
    number's good direction; the good way green ("positive"); a number to just watch, or one
    inside its range, neither ("neutral"). Before rules 3, or with no direction: red."""
    from othor.briefs import rules
    from othor.engine.detectors.common import spec_goals
    from othor.ontology.good_direction import effective

    d = (
        effective(spec.get("metrics") or {}, spec_goals(spec), metric)
        if rules.at_least(3)
        else None
    )
    if d is None:
        return "negative"
    if d["way"] == "watch":
        return "neutral"
    if d["way"] == "range":
        return "negative" if value < d["low"] or value > d["high"] else "neutral"
    return "positive" if way == d["way"] else "negative"


def _known_hit(
    known: list[tuple[dt.date, dt.date, str, list[str]]] | None,
    metric: str,
    g: str,
    period: dt.date,
) -> str | None:
    """The known pattern whose window covers this period of this number, by its label."""
    end = _end(g, period)
    return next(
        (
            lab
            for a, b, lab, ms in known or []
            if a <= end and period <= b and (not ms or metric in ms) and (end - period) <= (b - a)
        ),
        None,
    )


def tile(
    spec: dict[str, Any],
    metric: str,
    points: list[Point],
    record: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    run_date: dt.date,
    *,
    stale_as_of: dict[str, dt.date] | None = None,
    known: list[tuple[dt.date, dt.date, str, list[str]]] | None = None,
) -> dict[str, Any] | None:
    m = spec.get("metrics", {}).get(metric) or {}
    g = grain(m)
    unit = m.get("unit")
    name = str(m.get("name") or metric)
    s = _series(points, metric, g)
    if not s:
        return None
    period, value = s[-1]
    rec = next(
        (
            r
            for r in record
            if r["metric"] == metric and r["grain"] == g and r["period"] == period.isoformat()
        ),
        None,
    )
    goal = next((x for x in goals if x.get("metric") == metric), None)
    role = "neutral"
    compared: dt.date | None = None  # the period a "vs" comparison names
    if rec is not None and rec.get("lower") is not None and rec.get("upper") is not None:
        lo, hi = Decimal(rec["lower"]), Decimal(rec["upper"])
        below = _gap(unit, lo, value) if value < lo else None
        above = _gap(unit, hi, value) if value > hi else None
        # 0.33.1 (the 100-night run, 38 nights): a miss that rounds to 0% read "−0% vs band";
        # zero is never signed, so a miss too small to show is "in band"
        # figure style 11 (#295): in the usual-range words every page says ("1% below its usual
        # range", "within its usual range"), never "−1% vs band"; a run sealed before as it was
        plain = values.style_at_least(11)
        if not _none(below):
            text = range_words(str(below), "below") if plain else f"−{below} vs band"
            comp = _outside(text, str(below), "below")
            role = _role(spec, metric, "down", value)
        elif not _none(above):
            text = range_words(str(above), "above") if plain else f"+{above} vs band"
            comp = _outside(text, str(above), "above")
            role = _role(spec, metric, "up", value)
        else:
            comp = {"kind": "band", "text": values.word("usual.within") if plain else "in band"}
    elif goal is not None and goal.get("aggregate", "value") == "value":
        if values.style_at_least(9):  # the target in its unit, by the one formatter (0.48)
            target = values.goal_target(unit, goal["target"])
        else:  # a run sealed before wrote it bare ('45', '60 Cr')
            target = values.goal_value(unit, goal["target"], like=goal["target"]).replace(" d", "")
            target = target.replace(fmt.currency_symbol(), "")
        if goal.get("on_track"):
            comp = {"kind": "goal", "text": f"on track for {target} · vs target"}
            role = "positive"
        else:
            comp = {"kind": "goal", "text": f"target {target} · vs target"}
    else:
        span = (s[-1][0] - s[0][0]).days + 1 if g == "day" else len(s) * 7
        if g == "day" and span < BAND_WEEKS * 7:
            starts = s[0][0] + dt.timedelta(weeks=BAND_WEEKS)
            comp = {
                "kind": "history",
                "text": f"{len(s)} days of history · trend and "
                + ("usual range" if values.style_at_least(11) else "band")
                + f" from {fmt.day_month(starts)}",
            }
        elif len(s) >= 2 and s[-2][1]:
            before_p, before = s[-2]
            compared = before_p
            change = (value - before) / abs(before)
            share = values.style_at_least(9) and fmt.is_share(unit, before, value)
            if share:  # a share moves in points (0.48): 40% → 42% is '+2 points', never '+5%'
                gap = values.points(value - before, sign=False)
                still = gap == "0 points"
            else:
                gap, still = _pct(change), abs(change) < NO_CHANGE
            if still:
                comp = {"kind": "period", "text": f"no change vs {_when(g, before_p)}"}
            else:
                sign = "+" if change > 0 else "−"
                comp = {"kind": "period", "text": f"{sign}{gap} vs {_when(g, before_p)}"}
        else:
            n = len(s)
            comp = {"kind": "history", "text": f"{n} {g}{'' if n == 1 else 's'} of history"}
    if comp["kind"] == "band" and comp["text"] not in IN_RANGE:
        hit = _known_hit(known, metric, g, period)
        if hit:  # outside its band in a known pattern's week: say which (never unexplained)
            comp = {**comp, "text": f"{comp['text']} · {hit}"}
            role = "muted"
    elif comp["kind"] == "period" and compared is not None and values.style_at_least(21):
        # figure style 21 (the demo review, 21 Dec 2026): a change against last week, when either
        # week is a known pattern's, says which ("+378% vs week of 12 Oct · Diwali week"), never
        # an unexplained jump; the figure itself is unchanged
        hit = _known_hit(known, metric, g, period) or _known_hit(known, metric, g, compared)
        if hit:
            comp = {**comp, "text": f"{comp['text']} · {hit}"}
    stale = None
    if stale_as_of and metric in stale_as_of:
        stale = f"as of {stale_as_of[metric]:%a}"
    return {
        "metric": metric,
        "label": _label(name, g, period),
        "period": period.isoformat(),
        "grain": g,
        "value": values.text(unit, value),
        "raw": str(value),
        "comparison": comp,
        "role": role,
        "stale": stale,
        "chart": _chart(metric, name, unit, g, s[-SPARK:], record, role, comp["kind"]),
    }


def _chart(
    metric: str,
    name: str,
    unit: str | None,
    g: str,
    s: list[tuple[dt.date, Decimal]],
    record: list[dict[str, Any]],
    role: str,
    kind: str,
) -> str:
    by = {
        r["period"]: r
        for r in record
        if r["metric"] == metric and r["grain"] == g and r.get("lower") is not None
    }
    band_pts = [(p.isoformat(), by[p.isoformat()]) for p, _ in s if p.isoformat() in by]
    # rupees for a ₹ rate, lakh under a crore (#171: ₹3.6 a litre was drawn as 0.00 Cr)
    scale = values.chart_scale(
        unit, [v for _, v in s] + [r[k] for _, r in band_pts for k in ("lower", "upper")]
    )
    pts = tuple((p.isoformat(), values.chart_value(unit, v, scale)) for p, v in s)
    band = None
    if band_pts:
        band = Band(
            metric,
            0.8,
            tuple((p, values.chart_value(unit, r["lower"], scale)) for p, r in band_pts),
            tuple((p, values.chart_value(unit, r["upper"], scale)) for p, r in band_pts),
        )
    last = values.text(unit, s[-1][1])
    chart = ChartSpec(
        id=f"tile:{metric}:{g}:{s[-1][0].isoformat()}",
        kind="sparkline",
        title=f"{name} · {g}ly" if g != "day" else f"{name} · daily",
        unit=values.chart_unit(unit, scale),
        period=Period(g, s[0][0].isoformat(), s[-1][0].isoformat()),  # type: ignore[arg-type]
        series=(Series(metric, name, role, pts),),  # type: ignore[arg-type]
        band=band,
        alt_text=(
            chart_said(name, g, s, last)
            + (
                (
                    " against its usual range."
                    if values.style_at_least(11)
                    else " against its forecast band."
                )
                if band and kind == "band"
                else "."
            )
        ),
        provenance={"metric_id": metric},
    )
    return dump(chart)


def emphasis(t: dict[str, Any]) -> str:
    """How loud a stored tile is (owner, 11 Nov 2026; M15.3), worked out when it is shown so the
    brief's stored body never changes: "clear" (red) when it is outside its band by more than the
    band's half-width, or a goal falling behind; "edge" (dark, with a ring) when just outside;
    "in" (grey) inside its band; "" otherwise (a period or history comparison, or a known
    pattern that explains it)."""
    comp = (t.get("comparison") or {}).get("kind")
    if t.get("role") == "muted":
        return ""
    if comp == "goal":
        return "" if t.get("role") == "positive" else "clear"
    if comp != "band" or not t.get("chart"):
        return ""
    from othor.engine.finding_charts import load

    spec = load(t["chart"])
    if spec.band is None or not spec.series or not spec.series[0].points:
        return ""
    when, v = spec.series[0].points[-1]
    lo = next((y for d, y in spec.band.lower if d == when), None)
    hi = next((y for d, y in spec.band.upper if d == when), None)
    if lo is None or hi is None:
        return ""
    low, high, val = Decimal(str(lo)), Decimal(str(hi)), Decimal(str(v))
    if low <= val <= high:
        return "in"
    half = (high - low) / 2
    if t.get("role") in ("positive", "neutral"):
        # outside its band the good way, or a number to watch or inside its range (rules 3)
        return ""
    return "clear" if max(low - val, val - high) > half else "edge"
