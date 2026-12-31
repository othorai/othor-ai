# SPDX-License-Identifier: Apache-2.0
"""Charts for the checks that had none (0.41, docs/plans/sweep-charts.md "Built next"), built as
a page or an email is drawn from what the night stored: its results, its series and its probe
files. Never stored with a finding, so stored results and replay are untouched (the brief's
forecast breach item stores its chart from brief rules 4, sealed in the run's context).

- **Forecast breach:** the weekly (or monthly) line with the range expected for each period, as
  it was stated before the period arrived (the check's own forecasts of record), the period
  outside it marked; the card ends there, the finding page runs on to tonight and names a known
  week (a suppressed breach) on a grey line. Red the bad way, green the good way (0.40's good
  direction, owner 26 Nov 2026), ink for a number to just watch.
- **Lead/lag:** the follower and the leader moved on by its lead, each on its own scale (two
  lines), and how closely they move at each lead tried (lead bars), the chosen one marked. The
  same pair External Signals draws for an outside number.
- **Bimodal average:** orders by value in bands that widen to the right, the two typical values
  and the average marked (from the run's distribution probe: nothing new is read).
- **Process artefact:** counts per band around the limit (the `bins` probe, from 0.41's nights;
  an older night has none and shows no chart), the band under the limit red, the limit dashed.

Every value is copied from a stored result, series or probe, or counted from them here, and
each builder checks itself against the stored result (the lead bar it chose equals its stored
measure, the bands either side of the limit equal the check's counts): a chart that doesn't
agree with its finding is not drawn.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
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
from othor.core.numbers import N, join_range
from othor.engine.detectors.base import SeriesIndex
from othor.engine.finding_charts import _name, _scaled

# sizes (docs/12): the Sweep card, the finding page, its second chart, a phone, an email item
CARD = (520, 160)
PAGE = (620, 190)
BARS = (620, 150)
PHONE = (340, 160)
BARS_PHONE = (340, 140)
EMAIL = (520, 150)
SPARK = (300, 56)
CARD_PERIODS = 10  # a breach card: the periods up to the one outside its range
LINE_WEEKS = 30  # the two lines: the last 30 weeks
ALSO = ("lead_lag", "process_artefact", "bimodal_average")  # no money: Sweep's "Also found"

Row = tuple[str, float, float, float]  # (period, actual, lower, upper)


@dataclass(frozen=True)
class Drawn:
    """A finding's chart(s) as a page draws them: the chart, its phone twin (None: the same
    spec at 340 px), and a second chart under it on the finding page (the lead bars)."""

    main: ChartSpec
    phone: ChartSpec | None = None
    second: ChartSpec | None = None


# detector → fn(view, finding, card) -> Drawn | None, for a finding stored without a chart: the
# view is the page's run (its results, series, files and compiled spec). A plug-in registers its
# own (External Signals' outside move); looked up as the page is drawn, never stored.
Builder = Callable[[Any, dict[str, Any], bool], "Drawn | None"]
DRAWN: dict[str, Builder] = {}


def register_drawn(detector: str, fn: Builder) -> None:
    DRAWN[detector] = fn


def drawn(view: Any, f: dict[str, Any], *, card: bool = False) -> Drawn | None:
    fn = DRAWN.get(f.get("detector", ""))
    if fn is None:
        return None
    try:
        return fn(view, f, card)
    except (KeyError, ValueError, TypeError, ZeroDivisionError, IndexError):
        return None  # a chart is extra: the page draws without it


def _breach_drawn(view: Any, f: dict[str, Any], card: bool) -> Drawn | None:
    sl = f.get("slots") or {}
    grain = sl.get("grain") or "week"
    rows = breach_rows(view.results, f["metric"], grain)
    spec = view.compiled
    if card:
        main = forecast_breach(f, rows, spec, card=True)
        return Drawn(main) if main else None
    known = known_periods(view.results, f["metric"], grain)
    main = forecast_breach(f, rows, spec, known=known)
    if main is None:
        return None
    return Drawn(main, forecast_breach(f, rows, spec, known=known, phone=True))


def _iso(d: dt.date) -> str:
    return d.isoformat()


def _f(v: Any) -> float:
    return float(Decimal(str(v)))


# --- forecast breach ---------------------------------------------------------------------------


def breach_rows(results: Iterable[dict[str, Any]], metric: str, grain: str) -> list[Row]:
    """Each period the check tested on this number (its stored results): the actual and the
    range stated for it before it arrived."""
    out: dict[str, Row] = {}
    for r in results:
        sl = r.get("slots") or {}
        if (
            r.get("detector") != "forecast_breach"
            or r.get("metric") != metric
            or r.get("breakdown")
            or sl.get("kind") == "goal"
            or sl.get("grain") != grain
            or sl.get("lower") is None
            or sl.get("upper") is None
            or sl.get("actual") is None
        ):
            continue
        out[sl["period"]] = (sl["period"], _f(sl["actual"]), _f(sl["lower"]), _f(sl["upper"]))
    return [out[k] for k in sorted(out)]


def known_periods(results: Iterable[dict[str, Any]], metric: str, grain: str) -> dict[str, str]:
    """Periods of this number outside their range that a known pattern explains (a Diwali
    week): period → the pattern's name, from the stored reason."""
    out = {}
    for r in results:
        sl = r.get("slots") or {}
        why = str(r.get("reason") or "")
        if (
            r.get("detector") == "forecast_breach"
            and r.get("metric") == metric
            and sl.get("grain") == grain
            and why.startswith("suppressed by ")
        ):
            # its short name ("Diwali week"), not the pattern's whole description
            out[sl["period"]] = why.removeprefix("suppressed by ").split(":")[0].strip()
    return out


def breach_rows_from_record(
    record: Iterable[dict[str, Any]], points: Iterable[Any], metric: str, grain: str
) -> list[Row]:
    """The same rows from the run's forecasts of record and its points (the brief, which has no
    stored results): each period with a stated range and a complete actual."""
    actual = {
        p.period.isoformat(): float(p.value)
        for p in points
        if p.metric == metric
        and p.grain == grain
        and not p.breakdown
        and p.value is not None
        and p.complete
        and not p.stale
    }
    out: dict[str, Row] = {}
    for r in record:
        if r.get("metric") != metric or r.get("grain") != grain:
            continue
        if r.get("lower") is None or r.get("upper") is None or r["period"] not in actual:
            continue
        out[r["period"]] = (r["period"], actual[r["period"]], _f(r["lower"]), _f(r["upper"]))
    return [out[k] for k in sorted(out)]


def breach_tops(results: Iterable[dict[str, Any]]) -> dict[tuple[str, str], Decimal]:
    """The largest figure each forecast breach chart draws (every period tested on the number:
    its actual and the range stated for it), by (number, grain): a breach's words take it into
    their group, so words and chart read in one scale (figure style 13)."""
    out: dict[tuple[str, str], Decimal] = {}
    for r in results:
        sl = r.get("slots") or {}
        if r.get("detector") != "forecast_breach" or r.get("breakdown") or sl.get("kind") == "goal":
            continue
        try:
            vs = [abs(Decimal(str(sl[k]))) for k in ("actual", "lower", "upper")]
        except (KeyError, TypeError, ArithmeticError):
            continue
        k = (str(r.get("metric")), str(sl.get("grain")))
        out[k] = max([*vs, out.get(k, Decimal(0))])
    return out


def breach_role(slots: dict[str, Any]) -> Role:
    """Red the bad way, green the good way (owner, 26 Nov 2026), ink for a number to watch."""
    if slots.get("good_news"):
        return "good"
    return "neutral" if slots.get("watch") else "negative"


def forecast_breach(
    f: dict[str, Any],
    rows: list[Row],
    spec: dict[str, Any],
    *,
    card: bool = False,
    known: dict[str, str] | None = None,
    phone: bool = False,
) -> ChartSpec | None:
    """`card`: the periods up to the one outside its range (the card, the brief, the email);
    else on to tonight, a known period named on a grey line (left unlabelled on a phone: the
    caption names it)."""
    from othor.briefs import values as vals

    sl = f.get("slots") or {}
    if sl.get("kind") == "goal" or not sl.get("period"):
        return None
    at = sl["period"]
    keys = [r[0] for r in rows]
    if at not in keys:
        return None
    k = keys.index(at)
    shown = rows[max(0, k + 1 - CARD_PERIODS) : k + 1] if card else rows
    if len(shown) < 3:
        return None
    metric, grain = f["metric"], sl.get("grain") or "week"
    unit, div = _scaled(spec, metric, [v for r in shown for v in r[1:]])
    # figure style 13 (owner, 7 Dec 2026): the breach's own figures set the scale its words print
    # in, and the chart is drawn in it, so the same figure reads the same on the screen
    top = max((abs(v) for r in rows for v in r[1:]), default=None)
    top = None if top is None or f.get("breakdown_value") else top
    scale = vals.breach_scale(sl, top)
    group = vals.breach_group(sl, top)
    if scale is not None and unit.type == "currency":
        from othor.engine.finding_charts import money_unit_of

        unit, div = money_unit_of(scale)
    role = breach_role(sl)
    actual = rows[k][1]
    said = (
        vals.member(sl.get("unit"), group[0], group)
        if group is not None and unit.type in ("currency", "days")
        else vals.in_chart(sl.get("unit"), actual, unit)
    )
    marks = [
        Annotation("point", at=at, value=round(actual / div, 4), role=role),
        Annotation("vline", at=at, label=f"{_when(at, grain)} · {said}", role=role, style="dashed"),
    ]
    came = vals.text(sl.get("unit"), actual)
    band = vals.text_band(sl.get("unit"), rows[k][2], rows[k][3])
    if group is not None:  # figure style 13: as its words say them, one group
        came = said
        band = vals.member_range(sl.get("unit"), group[2], group[3], group)
    elif vals.style_at_least(12):  # figure style 12: what came in and its range one group (#316)
        came, lo_t, hi_t = vals.grouped(sl.get("unit"), (actual, rows[k][2], rows[k][3]))
        band = join_range(lo_t, hi_t)
    if not card:
        for p, name in sorted((known or {}).items()):
            if p != at and p in {r[0] for r in shown}:
                marks.append(
                    Annotation(
                        "vline",
                        at=p,
                        label=None if phone else f"{name}, known",
                        role="muted",
                        style="dashed",
                    )
                )
    name = _name(spec, metric)
    side = "above" if actual > rows[k][3] else "under"
    return ChartSpec(
        id=f"breach:{f.get('fingerprint', metric)}{':card' if card else ''}",
        kind="line",
        title=f"{name} · {'weekly' if grain == 'week' else 'monthly'}, with the range expected "
        f"before each {grain}",
        unit=unit,
        period=Period(grain, shown[0][0], shown[-1][0]),  # type: ignore[arg-type]
        series=(
            Series(
                "a",
                fmt.lower_first(name),
                "neutral",
                tuple((p, round(a / div, 4)) for p, a, _l, _u in shown),
            ),
        ),
        band=Band(
            "a",
            0.8,
            tuple((p, round(lo / div, 4)) for p, _a, lo, _u in shown),
            tuple((p, round(hi / div, 4)) for p, _a, _l, hi in shown),
            "forecast",
            role="muted",
            # the band's name sits at its right end: left off when the marked period is there
            label=None if at in {r[0] for r in shown[-3:]} else "expected",
        ),
        annotations=tuple(marks),
        provenance={"finding": str(f.get("fingerprint", "")), "metric_id": metric},
        alt_text=(
            f"{name} by {grain} with the range expected before each {grain}: "
            f"{_when(at, grain, long=True)} came in at {came}, {side} its expected {band}."
        ),
    )


def breach_range(f: dict[str, Any], spec: dict[str, Any]) -> ChartSpec | None:
    """A forecast breach with too few earlier periods for its line (brief rules 9): the period's
    range expected before it, the expected value, and where it came in, as a range bar from the
    finding's own slots (every label computed by code)."""
    from othor.briefs import values as vals
    from othor.charts.spec import Category

    sl = f.get("slots") or {}
    try:
        lo, hi, mid, actual = (float(sl[k]) for k in ("lower", "upper", "point", "actual"))
    except (KeyError, TypeError, ValueError):
        return None
    if sl.get("kind") == "goal" or not sl.get("period") or lo > hi:
        return None
    unit, grain, at = sl.get("unit"), sl.get("grain") or "week", sl["period"]
    name = _name(spec, f["metric"])
    when = _when(at, grain)
    said = vals.text(unit, actual)
    tx = {k: vals.text(unit, x) for k, x in (("lo", lo), ("hi", hi), ("mid", mid))}
    if vals.style_at_least(12):  # figure style 12: the bar's figures one group (#316)
        said, tx["lo"], tx["hi"], tx["mid"] = vals.grouped(unit, (actual, lo, hi, mid))
    return ChartSpec(
        id=f"breach-range:{f.get('fingerprint', f['metric'])}",
        kind="range_bar",
        title=f"{name} · {when}, against the range expected before it",
        alt_text=(
            f"{name}, {_when(at, grain, long=True)}: expected {tx['mid']}, most likely "
            f"{tx['lo']} to {tx['hi']}; it came in at {said}."
        ),
        categories=(
            Category("low", lo, "positive", label=tx["lo"]),
            Category("high", hi, "positive", label=tx["hi"]),
            Category("expected", mid, "neutral", label=tx["mid"]),
        ),
        annotations=(
            Annotation("threshold", value=actual, label=f"{when} · {said}", role=breach_role(sl)),
        ),
        provenance={"finding": str(f.get("fingerprint") or ""), "metric_id": f["metric"]},
    )


def _when(iso: str, grain: str, *, long: bool = False) -> str:
    d = dt.date.fromisoformat(iso)
    if grain == "week":
        return f"the week of {fmt.day_month(d)}" if long else fmt.day_month(d)
    return d.strftime("%B")


# --- two lines and the lead bars (lead/lag; External Signals) ----------------------------------


def two_lines(
    id_: str,
    title: str,
    follower: tuple[str, list[tuple[dt.date, float]], Unit, float],
    leader: tuple[str, list[tuple[dt.date, float]], Unit, float],
    lag: int,
    *,
    grain: str = "week",
    alt: str,
    leader_name: Any = None,
) -> ChartSpec | None:
    """`leader_name`: how the leader's name is written inside the label (External Signals: a proper
    name keeps its capital, #430); by default its first letter lower-cased, as before.

    The follower (ink) and the leader moved on by its lead (accent), each on its own range
    (two numbers with no shared unit: no value ticks); the leader's points keep their real dates
    (the hover says "drawn N weeks later"). (name, points, unit, divisor) each; `grain`: week
    or month."""
    from othor.charts.svg import _moved

    fname, fpts, funit, fdiv = follower
    lname, lpts, lunit, ldiv = leader
    weeks = [d for d, _v in fpts][-(LINE_WEEKS if grain == "week" else 24) :]
    if len(weeks) < 6:
        return None
    first, last = _iso(weeks[0]), _iso(weeks[-1])
    moved = [(d, v) for d, v in lpts if first <= _moved(_iso(d), lag, grain) <= last]
    if len(moved) < 4:
        return None
    return ChartSpec(
        id=id_,
        kind="line",
        title=title,
        unit=funit,
        period=Period(grain, first, last),  # type: ignore[arg-type]
        series=(
            Series(
                "follower",
                fmt.lower_first(fname),
                "neutral",
                tuple((_iso(d), round(v / fdiv, 4)) for d, v in fpts if _iso(d) >= first),
                scale="own",
                unit=funit,
            ),
            Series(
                "leader",
                f"{(leader_name or fmt.lower_first)(lname)}, moved on {lag} "
                f"{grain}{'s' if lag != 1 else ''}",
                "positive",
                tuple((_iso(d), round(v / ldiv, 4)) for d, v in moved),
                scale="own",
                unit=lunit,
                shift=lag,
            ),
        ),
        alt_text=alt,
    )


def lead_bars(
    id_: str,
    title: str,
    measures: dict[int, float],
    lag: int,
    *,
    axis: str,
    ring: int | None = None,
    alt: str,
) -> ChartSpec:
    """How closely the two move at each lead tried (upright bars either side of a faint 0), the
    chosen lead in accent and labelled "strongest", a ring above the bar a later check chose."""
    return ChartSpec(
        id=id_,
        kind="columns",
        title=title,
        unit=Unit("ratio", decimals=2),
        x=Axis("category", label=axis),
        y=YAxis(zero_line=True),
        categories=tuple(
            Category(
                str(k),
                round(v, 3),
                "positive" if k == lag else "muted",
                label="strongest" if k == lag else None,
            )
            for k, v in sorted(measures.items())
        ),
        annotations=(Annotation("point", at=str(ring), role="neutral"),)
        if ring is not None and ring in measures
        else (),
        alt_text=alt,
    )


def lead_lag(
    r: dict[str, Any], series: SeriesIndex, spec: dict[str, Any]
) -> tuple[ChartSpec, ChartSpec] | None:
    """The pair as the detector read it: its aligned weekly window, its own measure at each lead
    (the chosen lead's bar must equal its stored measure, else no chart)."""
    from othor.engine.detectors import pairs

    sl = r.get("slots") or {}
    if "lag_weeks" not in sl or r.get("statistic") is None:
        return None
    a, b, lag = str(sl["leader"]), str(sl["follower"]), int(sl["lag_weeks"])
    max_lag = int((r.get("params") or {}).get("max_lag_weeks") or 8)
    ps, x, y = pairs.aligned(series, a, b)
    start, end = (dt.date.fromisoformat(d) for d in r["window"])
    keep = [i for i, p in enumerate(ps) if start <= p <= end]
    if len(keep) <= max_lag + 6:
        return None
    ps = [ps[i] for i in keep]
    x, y = x[keep], y[keep]
    # version 2 (10 Dec 2026) measured the week-to-week changes; the lines still draw the levels
    v = str(r.get("version") or "1")
    dx, dy = (np.diff(x), np.diff(y)) if v.isdigit() and int(v) >= 2 else (x, y)
    measures = {k: pairs.lead_r(dx, dy, k) for k in range(1, max_lag + 1)}
    if abs(measures[lag] - _f(sl["r"])) > 1e-5:
        return None
    na, nb = _name(spec, a), _name(spec, b)
    fu, fd = _scaled(spec, b, list(y[-LINE_WEEKS:]))
    lu, ld = _scaled(spec, a, list(x))
    lines = two_lines(
        f"lead_lag:{a}:{b}:lines",
        f"{nb}, and {fmt.lower_first(na)} {lag} weeks earlier · weekly",
        (nb, list(zip(ps, y.tolist(), strict=True)), fu, fd),
        (na, list(zip(ps, x.tolist(), strict=True)), lu, ld),
        lag,
        alt=(
            f"{nb} by week, and {fmt.lower_first(na)} drawn {lag} weeks later than it happened; "
            "each line on its own scale."
        ),
    )
    if lines is None:
        return None
    bars = lead_bars(
        f"lead_lag:{a}:{b}:bars",
        f"How closely {fmt.lower_first(nb)} follows {fmt.lower_first(na)}, by weeks apart",
        measures,
        lag,
        axis=f"weeks {fmt.lower_first(na)} come first",
        alt=f"Of the {max_lag} leads tried, {fmt.lower_first(nb)} follows "
        f"{fmt.lower_first(na)} most closely {lag} weeks later.",
    )
    return lines, bars


# --- bimodal average ---------------------------------------------------------------------------

_NICE = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 6.0, 8.0)


def _edges(vals: np.ndarray) -> list[float]:
    """Bands that widen to the right, each about a quarter wider (₹10 K, 12.5 K, 15 K, 20 K …),
    from the decade under the 1st percentile to the 99th: the small and the large values get
    the same room, so two groups show as two humps."""
    lo, hi = np.percentile(vals, [1, 99])
    e0, e1 = math.floor(math.log10(lo)), math.ceil(math.log10(hi))
    edges = [m * 10.0**e for e in range(e0, e1 + 1) for m in _NICE]
    first = max(i for i, v in enumerate(edges) if v <= lo)
    last = min(i for i, v in enumerate(edges) if v >= hi)
    return edges[first : last + 1]


def _key(spec: dict[str, Any], metric: str, v: float) -> str:
    u = spec.get("metrics", {}).get(metric, {}).get("unit")
    return N.show(N.money(v), scale="auto") if u in ("inr", None) else N.show(N.count(v))


def bimodal(
    r: dict[str, Any], probes: dict[str, Any], spec: dict[str, Any]
) -> tuple[ChartSpec, float] | None:
    """(the chart, the share of values within 10% of the average): from the run's distribution
    probe, the same values the check read (their count and mean must match)."""
    sl = r.get("slots") or {}
    groups = sorted(sl.get("groups") or [], key=lambda g: _f(g["typical"]))
    if len(groups) != 2:
        return None
    key = r["series"][0].rsplit("|", 1)[-1]
    got = next(
        (d for p in probes.values() for d in p.get("distributions") or [] if d.get("key") == key),
        None,
    )
    if got is None:
        return None
    vals = np.array([float(v) for v in got.get("values") or [] if v is not None])
    vals = vals[vals > 0]
    mean = _f(sl["mean"])
    if len(vals) != int(sl["values"]) or abs(float(np.mean(vals)) - mean) > 0.01:
        return None
    edges = _edges(vals)
    counts = np.histogram(vals, bins=edges)[0]
    metric = r["metric"]
    cats = [Category(_key(spec, metric, edges[i]), float(n), "muted") for i, n in enumerate(counts)]

    def where(v: float) -> tuple[str, float] | None:
        i = next((k for k in range(len(edges) - 1) if edges[k] <= v < edges[k + 1]), None)
        if i is None:
            return None
        return cats[i].key, round(math.log(v / edges[i]) / math.log(edges[i + 1] / edges[i]), 3)

    from othor.briefs import values as vals_text

    unit = spec.get("metrics", {}).get(metric, {}).get("unit")
    marks = []
    for v, label, role in (
        (_f(groups[0]["typical"]), "typical", "positive"),
        (mean, "average", "negative"),
        (_f(groups[1]["typical"]), "typical", "positive"),
    ):
        at = where(v)
        if at is not None:
            marks.append(
                Annotation(
                    "vline",
                    at=at[0],
                    value=at[1],
                    label=f"{label} {vals_text.text(unit, v)}",
                    role=role,  # type: ignore[arg-type]
                )
            )
    near = float(np.mean(np.abs(vals - mean) <= 0.1 * mean))
    name = _name(spec, metric)
    a, b = (vals_text.text(unit, _f(g["typical"])) for g in groups)
    chart = ChartSpec(
        id=f"bimodal:{key}",
        kind="columns",
        title=f"{name} · how many fall in each band",
        unit=Unit("count"),
        x=Axis("category", label=f"{fmt.lower_first(name)} (bands widen to the right)"),
        categories=tuple(cats),
        annotations=tuple(marks),
        alt_text=(
            f"{name} falls in two groups, around {a} and {b}; the average of "
            f"{vals_text.text(unit, mean)} sits between them."
        ),
    )
    return chart, near


# --- process artefact --------------------------------------------------------------------------


def artefact(r: dict[str, Any], probes: dict[str, Any], spec: dict[str, Any]) -> ChartSpec | None:
    """Counts per band around the limit (the `bins` probe), the band just under the limit red,
    just over it ink, the limit a dashed red line; its two bands must equal the check's own."""
    sl = r.get("slots") or {}
    key = r["series"][0].removeprefix("threshold|")
    got = next(
        (b for p in probes.values() for b in p.get("bins") or [] if b.get("key") == key), None
    )
    if got is None or "limit" not in sl:
        return None
    band, first = Decimal(got["band"]), Decimal(got["from"])
    limit = Decimal(str(sl["limit"]))
    counts = [int(n) for n in got["counts"]]
    edges = [first + i * band for i in range(len(counts))]
    if limit not in edges or edges.index(limit) == 0:
        return None
    at = edges.index(limit)
    if counts[at - 1] != int(sl["below"]) or counts[at] != int(sl["above"]):
        return None
    from othor.briefs import values as vals
    from othor.engine.sweep_text import money

    # figure style 20 (#453): the bands' edges, the band and the limit one group ('₹4.5 L',
    # '₹0.5 L band', '₹5 L limit'); before, each by the one money rule ('₹50,000' beside '₹5 L')
    one = vals.style_at_least(20)
    said = N.group([N.money(x) for x in (*edges, band, limit)]) if one else None
    edge_t = said[: len(edges)] if said else [money(lo) for lo in edges]
    band_t, limit_t = (said[-2], said[-1]) if said else (money(band), money(limit))
    cats = []
    for i, n in enumerate(counts):
        under, over = i == at - 1, i == at
        cats.append(
            Category(
                edge_t[i],
                float(n),
                "negative" if under else "neutral" if over else "muted",
                label=N.show(N.count(n)) if under or over else None,
            )
        )
    label = str(sl.get("label") or "limit")
    return ChartSpec(
        id=f"artefact:{key}",
        kind="columns",
        title=f"{label.capitalize()} · how many in each {band_t} band",
        unit=Unit("count"),
        x=Axis("category", label=f"amount, each bar a {band_t} band"),
        categories=tuple(cats),
        annotations=(
            Annotation(
                "vline",
                at=cats[at].key,
                value=0.0,
                label=f"{limit_t} {label}",
                role="negative",
            ),
        ),
        alt_text=(
            f"{N.count(counts[at - 1])} in the {band_t} under the {limit_t} {label}, "
            f"{N.count(counts[at])} in the {band_t} over it."
        ),
    )


# --- Sweep's "Also found" (owner decision 3, 26 Nov 2026) --------------------------------------


def also_found(
    results: Iterable[dict[str, Any]],
    spec: dict[str, Any],
    series: SeriesIndex | None,
    probes: dict[str, Any],
) -> list[dict[str, Any]]:
    """What the checks found that has no money (a lead, a pile-up under a limit, an average
    over two groups): passed the night's test but carries no ₹, so never a finding, the brief or
    Home. Each with its plain words and its chart(s), built here."""
    q = Decimal(str(spec.get("detectors", {}).get("fdr_q", "0.01")))
    out = []
    for r in results:
        if r.get("detector") not in ALSO or r.get("reason") != "below materiality":
            continue
        if r.get("q_value") is None or Decimal(str(r["q_value"])) > q:
            continue
        got = _also(r, spec, series, probes)
        if got is not None:
            out.append(got)
    order = {d: i for i, d in enumerate(ALSO)}
    return sorted(out, key=lambda x: (order[x["detector"]], x["title"]))


def _also(
    r: dict[str, Any], spec: dict[str, Any], series: SeriesIndex | None, probes: dict[str, Any]
) -> dict[str, Any] | None:
    from othor.briefs import values as vals_text
    from othor.engine.sweep_text import money

    sl = r.get("slots") or {}
    d = r["detector"]
    key = f"{d}:{'|'.join(r['series'])}"
    if d == "lead_lag":
        na, nb = _name(spec, sl["leader"]), _name(spec, sl["follower"])
        lag = int(sl["lag_weeks"])
        tried = int((r.get("params") or {}).get("max_lag_weeks") or 8)
        charts = lead_lag(r, series, spec) if series is not None else None
        return {
            "detector": d,
            "key": key,
            "title": f"{na} moves about {N.count(lag)} weeks before {fmt.lower_first(nb)}",
            "line": (
                f"Of the {N.count(tried)} gaps tried, {N.count(lag)} weeks is the closest: "
                f"watch {fmt.lower_first(na)} to see {fmt.lower_first(nb)} coming."
            ),
            "charts": list(charts) if charts else [],
        }
    if d == "process_artefact":
        below, above = int(sl["below"]), int(sl["above"])
        label = str(sl.get("label") or "limit")
        share = below / (below + above) if below + above else 0
        chart = artefact(r, probes, spec)
        # figure style 20 (#453): the limit and the band under it one group ('₹5 L' and
        # '₹0.5 L'); before, each by the one money rule ('₹5 L' beside '₹50,000')
        if vals_text.style_at_least(20):
            lim_t, band_t = N.group([N.money(sl["limit"]), N.money(sl["band"])])
        else:
            lim_t, band_t = money(sl["limit"]), money(sl["band"])
        return {
            "detector": d,
            "key": key,
            "title": f"{N.count(below)} landed just under the {lim_t} {label}",
            "line": (
                f"{N.count(below)} in the {band_t} under it and {N.count(above)} "
                f"just over it: {N.percent(share)} of those near the limit sit under it."
            ),
            "charts": [chart] if chart else [],
        }
    if d == "bimodal_average":
        groups = sorted(sl.get("groups") or [], key=lambda g: _f(g["typical"]))
        if len(groups) != 2:
            return None
        unit = spec.get("metrics", {}).get(r["metric"], {}).get("unit")
        name = _name(spec, r["metric"])
        a, b = (vals_text.text(unit, _f(g["typical"])) for g in groups)
        wa, wb = (N.show(N.percent(_f(g["weight"]))) for g in groups)
        got = bimodal(r, probes, spec)
        near = f" Only {N.percent(got[1])} are within 10% of it." if got else ""
        return {
            "detector": d,
            "key": key,
            "title": f"{name} falls into two groups: a typical {a} and a typical {b}",
            "line": (
                f"{wa} sit around {a} and {wb} around {b}. The average, "
                f"{vals_text.text(unit, _f(sl['mean']))}, describes neither.{near}"
            ),
            "charts": [got[0]] if got else [],
        }
    return None


register_drawn("forecast_breach", _breach_drawn)
