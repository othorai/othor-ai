# SPDX-License-Identifier: Apache-2.0
"""One ChartSpec per finding (M6b, docs/12), built from the run's series and the finding's slots.
Pure and deterministic; stored in the finding so the page, the archive and replay show the same
chart.

- missing records (one account): its weekly invoices as bars that stop, then a dashed "no invoices"
  box to the run date (gap_block), from the run's entity probe. The group of silent accounts has
  no chart: its card shows their rows.

- rising variance: average line with the spread band (p10–p90, "middle 80%" on screen), a line
  where it starts widening;
- broken relationship: the two series indexed to 100, a region from the break;
- changepoint: the weekly series as a step, a line at the change;
- net hiding gross: contribution bars by breakdown value, with the total;
- concentration: the top-N share now and at the start;
- cross-source (keys): the unmatched records against those with a match.
"""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal
from typing import Any

import numpy as np

from othor.charts.spec import (
    Annotation,
    Axis,
    Band,
    Category,
    ChartSpec,
    Period,
    Role,
    Series,
    Unit,
    YAxis,
)
from othor.core import fmt
from othor.core.numbers import N
from othor.engine import sweep_text
from othor.engine.detectors.base import SeriesIndex
from othor.engine.detectors.common import percentile
from othor.engine.periods import period_start

WEEKS = 13  # the charts show about the last quarter
CR = Unit("currency", "INR", "cr", 2)
USD_M = Unit("currency", "USD", "m", 2)


def money_unit() -> tuple[Unit, float]:
    """The big money unit of the company's currency (M15.6): ₹ crore, or $ millions; with the
    divisor that turns a stored amount into it. Read at the run (the spec sets the currency)."""
    return (USD_M, 1e6) if fmt.is_usd() else (CR, 1e7)


def small_money_unit() -> tuple[Unit, float]:
    """₹ lakh, or $ thousands."""
    return (
        (Unit("currency", "USD", "k", 2), 1e3)
        if fmt.is_usd()
        else (Unit("currency", "INR", "l", 2), 1e5)
    )


def money_unit_of(scale: str) -> tuple[Unit, float]:
    """A money chart in a scale a group of figures printed in (`N.money_scale`: 'cr', 'l', 'b',
    'm', 'k', 'plain'), with the divisor that turns a stored amount into it (figure style 13: a
    breach's chart in its words' scale)."""
    cur = fmt.currency()
    sizes = {"cr": 1e7, "l": 1e5, "b": 1e9, "m": 1e6, "k": 1e3}
    if scale not in sizes:
        return Unit("currency", cur, "none", 0), 1.0
    return Unit("currency", cur, scale, 2), sizes[scale]  # type: ignore[arg-type]


PCT = Unit("percent", decimals=0)


def build(
    f: dict[str, Any],
    series: SeriesIndex,
    spec: dict[str, Any],
    probes: dict[str, Any] | None = None,
) -> str | None:
    """The finding's ChartSpec as its JSON text (the run's canonical outputs hold no floats);
    `ChartSpec.from_json` reads it back for `render_svg`. `probes` are the run's probe results
    (missing records draws from the entity probe)."""
    try:
        if f["detector"] == "missing_records":
            chart = _missing(f, spec, probes or {})
        else:
            fn = _BY.get(f["detector"])
            if fn is None:
                return None
            chart = fn(f, series, spec)
    except (KeyError, ValueError, ZeroDivisionError):
        return None
    return None if chart is None else dump(chart)


PRECISION = ".6f"  # every number in a stored chart: one fixed-precision string, written once


def _fix(o: Any) -> Any:
    if isinstance(o, bool) or o is None:
        return o
    if isinstance(o, float):
        return format(o, PRECISION)
    if isinstance(o, dict):
        return {k: _fix(v) for k, v in o.items()}
    if isinstance(o, list | tuple):
        return [_fix(v) for v in o]
    return o


def dump(chart: ChartSpec) -> str:
    """Canonical text for a stored chart: sorted keys, no spaces, numbers as fixed-precision
    strings, so replay compares the bytes (decided 5 Nov 2026)."""
    import json

    return json.dumps(
        _fix(chart.to_dict()), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def _num(v: Any) -> Any:
    return float(v) if isinstance(v, str) else v


def load(text: str) -> ChartSpec:
    """The stored text back to a ChartSpec for `render_svg` (numbers back to floats)."""
    import json

    d = json.loads(text)
    for s in d.get("series") or []:
        s["points"] = [[p[0], _num(p[1])] for p in s["points"]]
    if d.get("band"):
        for side in ("lower", "upper"):
            d["band"][side] = [[p[0], _num(p[1])] for p in d["band"][side]]
        d["band"]["level"] = _num(d["band"]["level"])
    for c in d.get("categories") or []:
        c["value"] = _num(c["value"])
    for a in d.get("annotations") or []:
        if a.get("value") is not None:
            a["value"] = _num(a["value"])
    return ChartSpec.from_dict(d)


def legend(spec: ChartSpec) -> list[dict[str, str]]:
    """Brief rules 18's Outside pair chart: a line chart of two or more lines names them (and a
    named shaded stretch) in a legend above it, on the page and in the email alike; [] for any
    other chart (drawn as before, its lines labelled on the chart)."""
    if spec.kind != "line" or len(spec.series) < 2:
        return []
    items = [{"name": s.name, "role": s.role, "mark": "line"} for s in spec.series]
    items += [
        {"name": a.label, "role": "muted", "mark": "area"}
        for a in spec.annotations
        if a.type == "region" and a.label
    ]
    return items


def named(text: str, names: dict[str, str]) -> str:
    """A stored chart's words with each source "in <key>" said as the page says it ("no match
    in the ERP", never "in erp_db"; #444, `naming.shown_all`); the stored text is unchanged."""
    import json

    from othor.connectors import naming

    if not text or not names:
        return text
    return json.dumps(
        naming.shown_all(json.loads(text), names),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def without_region_labels(spec: ChartSpec) -> ChartSpec:
    """The chart drawn under its legend: a shaded stretch is named in the legend, not on it."""
    import dataclasses

    return dataclasses.replace(
        spec,
        annotations=tuple(
            dataclasses.replace(a, label=None) if a.type == "region" else a
            for a in spec.annotations
        ),
    )


def shown(text: str) -> ChartSpec:
    """A stored chart as a page, the email or the PDF shows it today: `load`, with a label stored
    before text version 7 in today's plain words (#295, below); the stored text is unchanged."""
    import dataclasses

    c = load(text)
    if not sweep_text.v7():
        return c
    notes = tuple(
        dataclasses.replace(a, label=_R_LABEL.sub(r"\1 · moved together less", a.label))
        if a.label
        else a
        for a in c.annotations
    )
    alt = _R_ALT.sub(
        lambda m: f"the two {sweep_text.together_less(_r(m[1]), _r(m[2]))}.", c.alt_text or ""
    )
    return dataclasses.replace(c, annotations=notes, alt_text=alt)


# #295: a chart stored before text version 7 named the measure ("r 0.75 → −0.26"); it is shown in
# today's plain words, from the same stored figures; the stored text is unchanged
_R_LABEL = re.compile(r"^(.*) · r (−?\d+\.\d+) → (−?\d+\.\d+)$")
_R_ALT = re.compile(r"correlation fell from (−?\d+\.\d+) to (−?\d+\.\d+)\.")


def _r(text: str) -> Decimal:
    return Decimal(text.replace(fmt.MINUS, "-"))


def _unit(spec: dict[str, Any], metric: str) -> Unit:
    u = spec.get("metrics", {}).get(metric, {}).get("unit")
    if u == "inr":
        return money_unit()[0]
    if u == "days":
        return Unit("days", decimals=1)
    if u == "hours":
        return Unit("hours", decimals=1)
    if u in ("percent", "ratio"):
        return Unit("percent", decimals=1)
    return Unit("count")


def _scaled(spec: dict[str, Any], metric: str, values: list[float]) -> tuple[Unit, float]:
    """The metric's own unit; money in crore, lakh or plain rupees by the size of its values, so
    an order value of ₹56,000 doesn't read 0.0056 Cr (indigo2, 12 Nov 2026)."""
    u = _unit(spec, metric)
    ratio = spec.get("metrics", {}).get(metric, {}).get("unit") == "ratio"
    if ratio and not fmt.is_share("ratio", *values):  # a multiple, not a percent (#173)
        from othor.briefs import values as figures_

        # figure style 10 (0.48): drawn as one, '2.9×'; a run sealed before keeps "ratio"
        return Unit("times" if figures_.style_at_least(10) else "ratio", decimals=1), 1.0
    if u.type != "currency":
        return u, 1.0
    top = max((abs(v) for v in values), default=0.0)
    big, small = money_unit(), small_money_unit()
    if top >= big[1]:
        return big
    if top >= small[1]:
        return small
    return Unit("currency", fmt.currency(), "none", 0), 1.0


def _label(u: Unit, value: float) -> str:
    """ "average ₹56,114", "average 4.3 d", "average 2.9×": a value in its metric's unit. A
    chart of a multiple ("times", figure style 10) labels its average as one; a run sealed before
    drew it as "ratio" and wrote "2.9", and replays so."""
    from othor.briefs import values

    if u.type == "times":
        return values.text("ratio", value)
    if u.type == "currency":
        return N.show(N.money(value), scale="auto")
    # '14%', '4 d', never '14.0%' or '4.0 d' from figure style 11 (#294)
    if u.type == "days":
        return fmt.trimmed(f"{N.number(value):.1} d")
    if u.type == "hours":
        return fmt.trimmed(N.show(N.hours(value), decimals=1))
    if u.type == "percent":
        return fmt.trimmed(N.show(N.percent(value), decimals=1))
    return fmt.trimmed(N.show(N.number(value), decimals=1))


def _style15() -> bool:
    from othor.briefs import values

    return values.style_at_least(15)


def _name(spec: dict[str, Any], metric: str) -> str:
    return str(spec.get("metrics", {}).get(metric, {}).get("name") or metric)


def _iso(d: dt.date) -> str:
    return d.isoformat()


def _variance(f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]) -> ChartSpec | None:
    sl = f["slots"]
    day = series.get(f["metric"], "day", f["breakdown"], f["breakdown_value"])
    if day is None:
        return None
    end = dt.date.fromisoformat(f["window"][1])
    start = end - dt.timedelta(weeks=WEEKS)
    pairs = [(p, v) for p, v in zip(day.periods, day.values, strict=True) if np.isfinite(v)]
    mid, lo, hi = [], [], []
    w = end - dt.timedelta(days=(end.weekday() + 1) % 7)  # the Sunday on or before the end
    weeks = []
    while w > start:
        weeks.append(w)
        w -= dt.timedelta(weeks=1)
    for w in sorted(weeks):
        vals = [v for p, v in pairs if w - dt.timedelta(days=13) <= p <= w]
        if len(vals) < 3:
            continue
        mid.append((_iso(w), round(float(np.mean(vals)), 2)))
        lo.append((_iso(w), round(percentile(vals, 0.1), 2)))
        hi.append((_iso(w), round(percentile(vals, 0.9), 2)))
    if len(mid) < 4:
        return None
    where = f["breakdown_value"] or ""
    started = dt.date.fromisoformat(sl["started"])
    # the metric's own unit (it was days for every metric: built first for dispatch time)
    unit, div = _scaled(spec, f["metric"], [v for _, v in hi])
    if div != 1.0:
        mid, lo, hi = ([(d, round(v / div, 4)) for d, v in xs] for xs in (mid, lo, hi))
    mean = _label(unit if div == 1.0 else _unit(spec, f["metric"]), float(sl["mean_recent"]))
    # screen readers get the word ("4.3 days"), the chart's label the short form ("4.3 d")
    said = mean.replace(" d", " days") if mean.endswith(" d") else mean
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="line",
        title=f"{_name(spec, f['metric'])}, {where} · 2-week window",
        unit=unit,
        period=Period("week", mid[0][0], mid[-1][0]),
        # figure style 15 (#336): the line is named "average" alone and its end says its own
        # last figure ("average · 4.1 d"); the name held the finding's average too, so one label
        # read two ('average 4.3 d · 4.1 d'). A run sealed before keeps its name.
        series=(
            Series("avg", "average" if _style15() else f"average {mean}", "neutral", tuple(mid)),
        ),
        band=Band("avg", 0.8, tuple(lo), tuple(hi), "p10-p90", role="negative", label="middle 80%"),
        annotations=(
            Annotation(
                "vline",
                at=sl["started"],
                label=f"{fmt.day_month(started)} · spread starts widening",
                role="negative",
                style="dashed",
            ),
        ),
        provenance={"finding": f["fingerprint"], "metric_id": f["metric"]},
        alt_text=(
            f"{_name(spec, f['metric'])} at {where}: the spread from the lowest to the highest "
            f"tenth widened from "
            f"{fmt.day_month(started)} while the average held at {said}."
        ),
    )


def _weekly(series: SeriesIndex, metric: str) -> dict[dt.date, float]:
    for grain in ("week", "month"):
        s = series.get(metric, grain)
        if s is not None:
            return {p: float(v) for p, v in zip(s.periods, s.values, strict=True) if np.isfinite(v)}
    return {}


def _pair(f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]) -> ChartSpec | None:
    if str(f.get("version") or "1") != "1":
        return _pair_v2(f, series, spec)
    sl = f["slots"]
    a, b = f["entities"][:2]
    va, vb = _weekly(series, a), _weekly(series, b)
    days = sorted(set(va) & set(vb))
    brk = dt.date.fromisoformat(sl["break"])
    days = [d for d in days if d >= brk - dt.timedelta(weeks=WEEKS - 6)][-WEEKS:]
    if len(days) < 4 or not vb[days[0]] or not va[days[0]]:
        return None
    ratio = {d: va[d] / vb[d] for d in days if vb[d]}
    base_r, base_b = ratio[days[0]], vb[days[0]]
    na, nb = _name(spec, a), _name(spec, b)
    up = N.show(N.percent(sl["ratio_change"]), sign=True)
    from othor.briefs import values as vals

    # figure style 21 (#472): "per metre", as the finding's words say it, never "per unit"
    per = sweep_text._per(spec, b, nb) if vals.style_at_least(21) else "per unit"
    of = per if vals.style_at_least(21) else f"per unit of {nb.lower()}"
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="line",
        title=f"{na} {per} and {nb} · index",
        unit=Unit("ratio", decimals=0),
        period=Period("week", _iso(days[0]), _iso(days[-1])),
        series=(
            Series(
                "b",
                nb.lower(),
                "neutral",
                tuple((_iso(d), round(vb[d] / base_b * 100, 1)) for d in days),
            ),
            Series(
                "ratio",
                f"{na.lower()} {per} {up}",
                "negative",
                tuple((_iso(d), round(ratio[d] / base_r * 100, 1)) for d in days if d in ratio),
            ),
        ),
        annotations=(
            Annotation(
                "region",
                from_=sl["break"],
                to=_iso(days[-1]),
                label=_apart(f"from {fmt.day_month(brk)}", sl),
            ),
        ),
        provenance={"finding": f["fingerprint"], "metric_id": a},
        alt_text=(
            f"{na} {of} rose {up} from {fmt.day_month(brk)}; "
            + (
                f"the two {sweep_text.together_less(sl['r_before'], sl['r_after'])}."
                if sweep_text.v7()
                else f"correlation fell from {N.number(sl['r_before']):.2} to "
                f"{N.number(sl['r_after']):.2}."
            )
        ),
    )


def _apart(since: str, sl: dict[str, Any]) -> str:
    """A broken relationship's region label: "from 7 Sep · moved together less" (text version 7,
    #295); a run sealed before wrote the measure itself ("from 7 Sep · r 0.75 → −0.26")."""
    if sweep_text.v7():
        return f"{since} · moved together less"
    return f"{since} · r {N.number(sl['r_before']):.2} → {N.number(sl['r_after']):.2}"


def _pair_v2(f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]) -> ChartSpec | None:
    """Broken relationship 2 (#168, 0.41): the quantity its sentence states, one number per unit
    of the other (freight per metre), each week drawn light behind two levels, total over total
    before the break and since, so the gap between the levels is the "+8%" in the words. The
    version 1 chart (both series indexed to 100) is kept for runs made by version 1."""
    sl = f["slots"]
    a, b = f["entities"][:2]
    before, after = float(sl["ratio_before"]), float(sl["ratio_after"])
    va, vb = _weekly(series, a), _weekly(series, b)
    # version 3 (0.43.1): the weeks compared run from "from"; "break" is None when no break was
    # found, and the region then says how many weeks it covers rather than a date.
    # 0.43.5 (the 100-night run of 2 Dec): one date for the words and the chart. An open item's
    # words say the date it opened with ("since"), so the chart's region and levels split there
    # too; before, the region read "from 14 Sep" under "decoupled on 7 Sep"
    # (version 5 on; a run made by 3 or 4 replays with tonight's break)
    v5 = str(f.get("version", "")).isdigit() and int(str(f["version"])) >= 5
    dated = (sl.get("since") or sl.get("break")) if v5 else sl.get("break")
    start = dated or sl.get("from")
    brk = dt.date.fromisoformat(start)
    days = sorted(d for d in set(va) & set(vb) if vb[d])
    days = [d for d in days if d >= brk - dt.timedelta(weeks=WEEKS - 6)][-WEEKS:]
    if len(days) < 4 or days[0] >= brk or days[-1] < brk:
        return None
    na, nb = _name(spec, a), _name(spec, b)
    money = _unit(spec, a).type == "currency"
    unit = Unit("currency", fmt.currency(), "none", 2) if money else Unit("ratio", decimals=2)

    def say(v: float) -> str:
        return (
            N.show(N.money(v), scale="as_is", decimals=2 if abs(v) < 10 else None)
            if money
            else N.show(N.number(v), decimals=2)
        )

    up = N.show(N.percent(sl["ratio_change"]), sign=True)
    since = (
        f"from {fmt.day_month(brk)}"
        if dated or "weeks_together" not in sl
        else f"last {N.count(sl['weeks_after'])} weeks"
    )
    last_before = max(d for d in days if d < brk)
    role: Role = "negative" if float(sl["ratio_change"] or 0) > 0 else "neutral"
    from othor.briefs import values as vals

    style21 = vals.style_at_least(21)  # #472: the finding's own "per metre"
    per = sweep_text._per(spec, b, nb) if style21 else f"per unit of {nb.lower()}"
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="line",
        title=f"{na} {per} · weekly",
        unit=unit,
        period=Period("week", _iso(days[0]), _iso(days[-1])),
        series=(
            Series(
                "ratio",
                f"{per}, each week" if style21 else "per unit, each week",
                "muted",
                tuple((_iso(d), round(va[d] / vb[d], 4)) for d in days),
            ),
        ),
        annotations=(
            Annotation(
                "region",
                from_=start,
                to=_iso(days[-1]),
                label=_apart(since, sl),
            ),
            Annotation(
                "level",
                from_=_iso(days[0]),
                to=_iso(last_before),
                value=round(before, 4),
                label=f"{say(before)} before",
                role="neutral",
            ),
            Annotation(
                "level",
                from_=start,
                to=_iso(days[-1]),
                value=round(after, 4),
                label=f"{say(after)} since · {up}",
                role=role,
            ),
        ),
        provenance={"finding": f["fingerprint"], "metric_id": a},
        alt_text=(
            f"{na} {per}: {say(before)} before {fmt.day_month(brk)}, "
            f"{say(after)} since ({up}, total over total); "
            + (
                f"the two {sweep_text.together_less(sl['r_before'], sl['r_after'])}."
                if sweep_text.v7()
                else f"correlation fell from {N.number(sl['r_before']):.2} to "
                f"{N.number(sl['r_after']):.2}."
            )
        ),
    )


def _step(f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]) -> ChartSpec | None:
    sl = f["slots"]
    wk = series.get(f["metric"], "week", f["breakdown"], f["breakdown_value"])
    if wk is None:
        return None
    change = dt.date.fromisoformat(sl["change_week"])
    pts = [
        (p, float(v))
        for p, v in zip(wk.periods, wk.values, strict=True)
        if np.isfinite(v) and p >= change - dt.timedelta(weeks=10)
    ][-26:]
    if len(pts) < 4:
        return None
    unit, scale = _scaled(spec, f["metric"], [v for _, v in pts])
    name = _name(spec, f["metric"])
    # 0.40: a step its good direction reads as good news is drawn green; a watched one plain
    role: Role = "positive" if sl.get("good_news") else "neutral" if sl.get("watch") else "negative"
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="step",
        title=f"{name} · weekly",
        unit=unit,
        period=Period("week", _iso(pts[0][0]), _iso(pts[-1][0])),
        series=(Series("v", name, role, tuple((_iso(p), round(v / scale, 4)) for p, v in pts)),),
        annotations=(
            Annotation(
                "vline",
                at=sl["change_week"],
                label=f"week of {fmt.day_month(change)}",
                role=role,
                style="dashed",
            ),
        ),
        provenance={"finding": f["fingerprint"], "metric_id": f["metric"]},
        alt_text=(
            f"{name}, weekly: a step in the week of {fmt.day_month(change)} that has held since."
        ),
    )


def fold_below(spec: dict[str, Any]) -> Decimal:
    """Parts that moved less than a fifth of the company's floor fold into "Other" (₹1 L of the
    default ₹5 L; M15.6: the floor is the owner's, in their currency)."""
    return Decimal(str(spec.get("detectors", {}).get("materiality_inr", "500000"))) / 5


PARTS_SHOWN = 3  # figure style 19, option C: the largest moves drawn when no pair is named


def _others(spec: dict[str, Any], f: dict[str, Any], n: int) -> str:
    """The folded bar's name: "6 other channels", "1 other channel", in the Business Model's own
    words for the breakdown when it has them ("6 other branches"), else "N others"."""
    bd = str(f.get("breakdown") or "")
    words = (spec.get("probes", {}).get("entities", {}).get(bd, {}) or {}).get("words") or {}
    one = str(words.get("noun") or f.get("family_breakdown") or bd.replace("_", " ")).strip()
    many = str(words.get("plural") or (fmt.plural(one) if one else "")).strip()
    if not one:
        return f"{N.count(n)} other{'s' if n != 1 else ''}"
    return f"{N.count(n)} other {one if n == 1 else many}"


def _by(spec: dict[str, Any], f: dict[str, Any]) -> str:
    """The chart title's breakdown: "by region" from figure style 19 (the Business Model's own
    noun when it has one), "by breakdown" before."""
    from othor.briefs import values as vals

    if not vals.style_at_least(19):
        return str(f.get("family_breakdown") or "breakdown")
    bd = str(f.get("breakdown") or "")
    words = (spec.get("probes", {}).get("entities", {}).get(bd, {}) or {}).get("words") or {}
    return str(words.get("noun") or f.get("family_breakdown") or bd.replace("_", " ") or "part")


def _folded(
    f: dict[str, Any], spec: dict[str, Any], contrib: dict[str, Decimal]
) -> tuple[list[str], str | None, Decimal]:
    """Figure style 19 (owner, 14 Dec 2026; previews parts-chart-1214): the parts drawn, the
    folded bar's name and its amount. A pair named by the finding (option B): exactly those two,
    the fall first. No pair (option C): the three largest moves by size, then 'N others'."""
    sl = f["slots"]
    fall = (sl.get("fall") or {}).get("name")
    rise = (sl.get("rise") or {}).get("name")
    paired = fall in contrib and rise in contrib and fall != rise
    shown: list[str]
    if paired:
        shown = [str(fall), str(rise)]
    else:
        shown = sorted(contrib, key=lambda k: (-abs(contrib[k]), k))[:PARTS_SHOWN]
    rest = [k for k in contrib if k not in shown]
    if not rest:
        return shown, None, Decimal(0)
    n = len(rest)
    rest_name = _others(spec, f, n) if paired else f"{N.count(n)} other{'s' if n != 1 else ''}"
    return shown, rest_name, Decimal(sl["net"]) - sum((contrib[k] for k in shown), Decimal(0))


def _nhg(f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]) -> ChartSpec | None:
    sl = f["slots"]
    contrib = {k: Decimal(v) for k, v in sl["contributions"].items()}
    import dataclasses

    from othor.briefs import values as vals

    unit, div = money_unit()
    folded_name: str | None = None
    if vals.style_at_least(19):
        big, folded_name, folded = _folded(f, spec, contrib)
    else:
        fold = fold_below(spec)
        big = sorted((k for k, v in contrib.items() if abs(v) >= fold), key=lambda k: contrib[k])
    bars = [
        Category(k, round(float(contrib[k]) / div, 2), "negative" if contrib[k] < 0 else "positive")
        for k in big
    ]
    if folded_name is not None:
        # a rest under a thousandth of the largest part is nothing beside it: said as ₹0, not
        # ₹2.76 beside crores (a rounding remainder of the parts)
        if abs(folded) * 1000 < max(abs(contrib[k]) for k in big):
            folded = Decimal(0)
        bars.append(Category(folded_name, round(float(folded) / div, 2), "muted"))
        contrib = {**contrib, folded_name: folded}
    total = Category("Total", round(float(Decimal(sl["net"])) / div, 2), "neutral", total=True)
    cats = (*bars, total)

    if vals.style_at_least(20):
        # figure style 20 (#440, owner 19 Dec 2026): the parts and their total are one group,
        # as the finding's words say them ('South −₹1.40 Cr', 'West +₹1.21 Cr', 'Total −₹0.19 Cr')
        exact = {**contrib, "Total": Decimal(sl["net"])}
        shown = N.group([N.money(exact[c.key]) for c in cats], sign=True)
        cats = tuple(dataclasses.replace(c, label=t) for c, t in zip(cats, shown, strict=True))
    elif vals.style_at_least(14):
        # figure style 14 (the finding panel review, owner 7 Dec 2026): each bar says its figure
        # as the finding's words do ('−₹19 L' total, 'South −₹1.4 Cr'), not '−₹0.19 Cr'
        exact = {**contrib, "Total": Decimal(sl["net"])}
        cats = tuple(
            dataclasses.replace(c, label=N.show(N.money(exact[c.key]), sign=True)) for c in cats
        )
    said = (
        ", ".join(f"{c.key} {c.label}" for c in cats)
        if vals.style_at_least(14)
        else ", ".join(
            f"{c.key} {N.show(_cat_money(c.value, div), scale='auto', sign=True)}" for c in cats
        )
    )
    name = _name(spec, f["metric"])
    prev, now = (dt.date.fromisoformat(sl[k]).strftime("%b") for k in ("previous", "period"))
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="bars_contribution",
        title=f"{name} change by {_by(spec, f)} · {now} vs {prev}",
        unit=unit,
        x=Axis("category"),
        categories=cats,
        provenance={"finding": f["fingerprint"], "metric_id": f["metric"]},
        alt_text=f"{name} change, {now} vs {prev}: {said}.",
    )


def _cat_money(value: float, div: float) -> Any:
    """A bar's value (in the chart's scale) back to money, a typed value."""
    return N.money(Decimal(str(value)) * Decimal(str(div)))


def _concentration(f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]) -> ChartSpec:
    sl = f["slots"]
    n = int(sl.get("top_n") or 4)
    now, start = float(sl["share_now"]), float(sl["share_start"])
    month = dt.date.fromisoformat(sl["start"]).strftime("%B")
    name = _name(spec, f["metric"])
    from othor.engine.sweep_text import breakdown_plural

    who = breakdown_plural(spec, f)  # #302 (figure style 16): "Top 4 branches' share"
    who += "'" if who.endswith("s") else "'s"
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="bars_share",
        title=f"Top {n} {who} share of the {name.lower()}",
        unit=PCT,
        x=Axis("category"),
        categories=(
            Category("Today", now, "neutral", label=f"Top {n} · {N.percent(now)}"),
            Category(month, start, "muted", label=N.show(N.percent(start))),
        ),
        provenance={"finding": f["fingerprint"], "metric_id": f["metric"]},
        alt_text=(
            f"Top {n} {who} share of the {name.lower()}: {N.percent(now)} today, "
            f"{N.percent(start)} in {month}."
        ),
    )


def _cross(f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]) -> ChartSpec | None:
    sl = f["slots"]
    if "count" not in sl:
        return None
    from othor.engine.sweep_text import money

    n, noun = int(sl["count"]), sl.get("noun") or "records"
    if "checked" not in sl or int(sl["checked"]) < n:
        return None  # #444: how many were checked is unknown, so no "Matched" bar, never a 0
    matched = int(sl["checked"]) - n
    from othor.briefs import values as vals

    if matched == 0 and vals.style_at_least(20):
        return None  # #452: every record checked is unmatched; a 0 bar says nothing
    total = n + matched
    rsrc = sl.get("right_source") or str(sl.get("right", "")).partition(" in ")[2]
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="bars_share",
        title=f"{noun.capitalize()} {sl.get('lag_days')}+ days old, with and without a match",
        unit=PCT,
        x=Axis("category"),
        y=YAxis(zero_based=True),
        categories=(
            Category(
                "No match",
                n / total if total else 1.0,
                "neutral",
                label=f"{N.count(n)} {noun} · {money(f['money'])}",
            ),
            Category(
                "Matched",
                matched / total if total else 0.0,
                "negative",
                label=f"{N.count(matched)} {noun}",
            ),
        ),
        provenance={"finding": f["fingerprint"]},
        alt_text=(
            f"{N.count(n)} {noun} ({money(f['money'])}) have no match in {rsrc}; "
            f"{N.count(matched)} do."
        ),
    )


GAP_WEEKS = 10  # bars before the gap


def _missing(f: dict[str, Any], spec: dict[str, Any], probes: dict[str, Any]) -> ChartSpec | None:
    """One account gone quiet: its weekly invoice value up to its last invoice, then the gap."""
    name = f.get("breakdown_value")
    sl = f.get("slots") or {}
    if not name or f.get("state") == "measured" or "gap_days" not in sl:
        return None  # the group of silent accounts, or a paused account: no chart
    probe = (probes.get("entities") or {}).get(f["breakdown"]) or {}
    days: dict[dt.date, float] = {}
    for who, day, value in probe.get("events", []):
        if str(who) == name:
            d = dt.date.fromisoformat(day)
            days[d] = days.get(d, 0.0) + float(value)
    if not days:
        return None
    last = dt.date.fromisoformat(sl["last"])
    end = dt.date.fromisoformat(f["window"][1])
    last_week = period_start(last, "week")  # the Monday of its last invoice
    weeks = [last_week - dt.timedelta(weeks=k) for k in range(GAP_WEEKS - 1, -1, -1)]
    pts = []
    for w in weeks:
        total = sum(v for d, v in days.items() if w <= d < w + dt.timedelta(days=7))
        pts.append((_iso(w), round(total, 2)))
    if sum(1 for _, v in pts if v > 0) < 4:
        return None
    gap_from = last_week + dt.timedelta(weeks=1)
    # version 3 (#182): the entity's own event word ("policies"), "invoices" before (replay)
    from othor.engine import sweep_text

    words = sweep_text._entity_words(spec, f)
    events = fmt.plural(words["event"]) if sweep_text.v3() and words["own"] else "invoices"
    return ChartSpec(
        id=f"finding:{f['fingerprint']}",
        kind="gap_block",
        title=f"{name} · {events}, weekly",
        unit=_unit(spec, f["metric"]),
        period=Period("week", pts[0][0], _iso(end)),
        series=(Series("inv", events[:1].upper() + events[1:], "neutral", tuple(pts)),),
        annotations=(
            Annotation(
                "region", from_=_iso(gap_from), to=_iso(end), label=f"no {events}", style="dashed"
            ),
        ),
        provenance={"finding": f["fingerprint"], "metric_id": f["metric"]},
        alt_text=(
            f"{name}, weekly {events} from {fmt.day_month(weeks[0])}: none since "
            f"{fmt.day_month(last)}, {N.count(sl['gap_days'])} days."
        ),
    )


def _one(noun: str) -> str:
    from othor.engine import sweep_text

    return sweep_text._one(noun)


_BY = {
    "rising_variance": _variance,
    "broken_relationship": _pair,
    "changepoint": _step,
    "net_hiding_gross": _nhg,
    "concentration": _concentration,
    "cross_source": _cross,
}
