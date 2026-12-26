# SPDX-License-Identifier: Apache-2.0
"""Chat 2.0's read tools (0.43, M43.4): why a number changed, a number by one breakdown, two
periods side by side, how a number is worked out (and who set each part), and where a goal is
heading. Each reads what the night stored (the run's series, findings, forecasts and the
compiled spec) and says it by code: the figures, the table, the chart (a ChartSpec, drawn by
render_svg in the view), the next-step chips and the focus a follow-up reuses. None reads a
source, none writes, none calls a model.

A breakdown the night doesn't work out for a number gets the "not available yet" card (plan
6e): what stored results do show, why the rest isn't there, and, when code can check it, a
draft that adds the breakdown (applied only by the owner; first figures after tonight's run)."""

from __future__ import annotations

import contextlib
import datetime as dt
import re
from decimal import Decimal
from typing import Any

import sqlalchemy as sa

from othor.chat import chips
from othor.core import fmt
from othor.core.numbers import N
from othor.tools import Card, Ctx, Refused, Tool, register
from othor.tools.read import NO_RUN, _provenance, _rd

MONTH = re.compile(r"^(\d{4})-(\d{2})(?:-(\d{2}))?$")
MAX_PARTS = 8  # rows a breakdown table shows (the rest fold into one "All other …" row)
# #275 (0.47): the breakdown cap's rest, summed by the night (othor.engine.compute.OTHER): never
# one part. It is written "All other customers" and always comes last, never ranked.
KEPT_TOGETHER = "Other"


# --- shared --------------------------------------------------------------------------------------


def _numbers(ctx: Ctx) -> list[Any]:
    """The numbers a question can name: every live one, or a member's own (0.49), so a name
    resolves, and a near miss suggests, only within their part."""
    from othor import figures
    from othor.briefs.scope import viewer_keeps
    from othor.core import viewing
    from othor.ontology import service

    spec = figures.latest_spec(ctx.s) if viewing.scope() is not None else None
    return [
        r
        for r in service.active(ctx.s, ["metric"])
        if r.body.get("status") not in ("declined", "suggested")
        and (spec is None or viewer_keeps(spec, "metric", r.key))
    ]


def resolve(ctx: Ctx, want: str) -> tuple[Any | None, list[Any]]:
    """(the one number `want` names, or None; the numbers it could mean when it fits several).
    An exact name or key wins; else the numbers whose name or key starts a word with it."""
    want = str(want or "").strip().lower()
    if not want:
        return None, []
    recs = _numbers(ctx)
    exact = [r for r in recs if r.key == want or str(r.body.get("name") or "").lower() == want]
    if len(exact) == 1:
        return exact[0], []
    word = re.compile(rf"\b{re.escape(want)}", re.I)
    near = [
        r
        for r in recs
        if word.search(str(r.body.get("name") or "")) or word.search(r.key.replace("_", " "))
    ]
    if len(near) == 1:
        return near[0], []
    return None, near


def _name(rec: Any) -> str:
    return str(rec.body.get("name") or rec.key)


def _ambiguous(tool: str, want: str, near: list[Any]) -> Card:
    """A word that fits several numbers: the turn asks one question, its choices these."""
    return Card(
        tool,
        f"Numbers that match “{want}”",
        lines=[_name(r) for r in near[:4]],
        data={"ambiguous": [{"key": r.key, "name": _name(r)} for r in near[:4]]},
    )


def _one(ctx: Ctx, tool: str, want: str) -> tuple[Any | None, Card | None]:
    rec, near = resolve(ctx, want)
    if rec is not None:
        return rec, None
    if len(near) > 1:
        return None, _ambiguous(tool, want, near)
    raise Refused(f"there's no number called {want}")


def _entry(rd: Any, key: str) -> dict[str, Any]:
    return dict(rd.spec.get("metrics", {}).get(key) or {})


def _grain(entry: dict[str, Any]) -> str:
    from othor.briefs import tiles

    return tiles.grain(entry)


def _points(rd: Any, key: str) -> list[Any]:
    from othor.web import run_cache

    if rd.files is None:
        return []
    pts = list(run_cache.by_metric(rd.files.series).get(key, ()))
    return member_points(rd.spec, key, pts)


def member_points(spec: dict[str, Any], key: str, pts: list[Any]) -> list[Any]:
    """Members 2.0: a member's tools read the stored points in their part only: the number's
    total when they may see it, and the values of their `only` breakdowns they cover."""
    from othor.briefs.scope import place_in
    from othor.core import viewing

    view = viewing.scope()
    if view is None:
        return pts
    # the asked number was checked at the gate (othor.tools._member_args); its parts are read
    # to work it out, each only where the member's part reaches
    total = place_in(spec, view, key, None, None)
    kept = [
        p
        for p in pts
        if (total if not p.breakdown else place_in(spec, view, key, p.breakdown, p.breakdown_value))
    ]
    if total:
        return kept
    return kept + _their_total(spec, view, key, kept)


def _their_total(
    spec: dict[str, Any], view: dict[str, Any], key: str, kept: list[Any]
) -> list[Any]:
    """A member's "total" of a number they see only in part: their one value of it (North's
    net revenue), or the sum of their values where the number adds up (two regions' sales).
    So a tool's headline figure is their part, never the company's."""
    from othor.briefs.scope import only_of

    e = dict((spec.get("metrics") or {}).get(key) or {})
    for by, values in only_of(view).items():
        mine = [p for p in kept if p.breakdown == by and p.breakdown_value in values]
        if not mine or (len(values) > 1 and not parts_add_up(e)):
            continue
        sums: dict[tuple[str, Any], Any] = {}
        first: dict[tuple[str, Any], Any] = {}
        for p in mine:
            k = (p.grain, p.period)
            if p.value is None:
                continue
            sums[k] = sums.get(k, Decimal(0)) + p.value
            first.setdefault(k, p)
        return [
            first[k]._replace(breakdown="", breakdown_value=None, value=v)
            for k, v in sorted(sums.items(), key=lambda kv: (kv[0][0], kv[0][1]))
        ]
    return []


def _totals(points: list[Any], key: str, g: str) -> dict[dt.date, Decimal]:
    return {
        p.period: p.value
        for p in points
        if p.metric == key and p.grain == g and p.breakdown == "" and p.complete
        if p.value is not None
    }


def _parts(points: list[Any], key: str, g: str, by: str) -> dict[str, dict[dt.date, Decimal]]:
    out: dict[str, dict[dt.date, Decimal]] = {}
    for p in points:
        ok = p.metric == key and p.grain == g and p.breakdown == by and p.complete
        if ok and p.value is not None and p.breakdown_value is not None:
            out.setdefault(p.breakdown_value, {})[p.period] = p.value
    return out


def _rolled(
    points: list[Any], key: str, g: str, by: str, value: str | None, run_date: dt.date | None
) -> dict[dt.date, Decimal]:
    """A balance's daily snapshots as the last day of each complete week or month (0.43.2)."""
    from othor.engine import periods

    last: dict[dt.date, tuple[dt.date, Decimal]] = {}
    for p in points:
        if p.metric != key or p.grain != "day" or p.breakdown != by or p.value is None:
            continue
        if by and p.breakdown_value != value:
            continue
        start = periods.period_start(p.period, g)
        if start not in last or last[start][0] < p.period:
            last[start] = (p.period, p.value)
    return {
        k: v for k, (_, v) in last.items() if run_date is None or periods.complete(k, g, run_date)
    }


def series(
    points: list[Any],
    key: str,
    g: str,
    e: dict[str, Any],
    *,
    by: str = "",
    value: str | None = None,
    run_date: dt.date | None = None,
) -> dict[dt.date, Decimal]:
    """A number's series at grain `g` as stored, reaching its latest stored day (0.43.2, the 1 Dec
    overdue question: a balance's weekly points stopped at 27 Sep, where its back-filled history
    ended, while its daily snapshots ran on to November, so "the week of 19 Oct" was explained
    as 27 Sep). For a snapshot number, the periods after the last stored one at `g` are the last
    daily value in each complete period, as the night's own roll-up makes them; a stored period
    is never replaced. A flow is left exactly as stored."""
    own = _parts(points, key, g, by).get(value or "", {}) if by else _totals(points, key, g)
    if str(e.get("kind") or "flow") != "snapshot" or g not in ("week", "month"):
        return own
    rolled = _rolled(points, key, g, by, value, run_date)
    end = max(own) if own else None
    return {**own, **{k: v for k, v in rolled.items() if end is None or k > end}}


def all_parts(
    points: list[Any], key: str, g: str, by: str, e: dict[str, Any], run_date: dt.date | None
) -> dict[str, dict[dt.date, Decimal]]:
    """Each part of breakdown `by`, as `series` reaches the latest stored day."""
    names = {
        p.breakdown_value
        for p in points
        if p.metric == key and p.breakdown == by and p.breakdown_value is not None
    }
    out = {v: series(points, key, g, e, by=by, value=v, run_date=run_date) for v in sorted(names)}
    return {v: s for v, s in out.items() if s}


def value_name(rd: Any, by: str, v: Any) -> str:
    """A breakdown value as the owner reads it (0.43.2: "key", "mid", "small" showed raw): the
    Business Model's own label for it when the breakdown has one, else the value with its first
    letter capitalised when it is a lower-case code ("small_business" → "Small business");
    any other value as stored. Nothing is invented."""
    raw = str(v)
    if raw == KEPT_TOGETHER:
        return rest_label(rd, by)
    labels = (rd.spec.get("breakdowns", {}).get(by) or {}).get("values") or {}
    if isinstance(labels, dict) and labels.get(raw):
        return str(labels[raw])
    if re.fullmatch(r"[a-z][a-z0-9_]*", raw):
        words = raw.replace("_", " ")
        return words[:1].upper() + words[1:]
    return raw


CATCH_ALL = frozenset(
    {"other", "others", "unknown", "misc", "miscellaneous", "none", "n/a", "na", "blank", "rest"}
)


def rest_label(rd: Any, by: str, n: int = 0) -> str:
    """#275 (0.47): the rest of a breakdown, summed, in plain words: "All other customers (41)".
    The count only when it is known (the night's own cap doesn't keep how many it summed)."""
    out = f"All other {plural(_bd_name(rd, by))}"
    return f"{out} ({N.count(n)})" if n else out


def split_rest(items: list[Any]) -> tuple[list[Any], list[Any]]:
    """(the named parts, the night's rest) of (value, …) pairs: the rest is never ranked."""
    return (
        [x for x in items if str(x[0]) != KEPT_TOGETHER],
        [x for x in items if str(x[0]) == KEPT_TOGETHER],
    )


def catch_all(name: str) -> bool:
    """A breakdown value that names no one ("Other", "Unknown", "(blank)", "Others (12)", "All
    other customers (41)"): no drill-in or one-off question is offered for it."""
    if str(name or "").lower().startswith("all other "):
        return True
    low = re.sub(r"\(.*?\)|[^a-z/ ]", " ", str(name or "").lower()).strip()
    return not low or " ".join(low.split()) in CATCH_ALL


def possessive(name: str) -> str:
    """ "South's", "31–60 days'" (never "days's")."""
    name = str(name)
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def money_column(unit: str | None, vals: list[Decimal], *, signed_: bool = False) -> list[str]:
    """One style down a column (0.43.2: "+₹41,328" sat beside "₹3.51 L"), by the one formatter
    (`values.column`): a share's change in points, a part of a day kept on every row."""
    from othor.briefs import values

    return values.column(unit, vals, signed=signed_)


def when(g: str, period: dt.date) -> str:
    if g == "month":
        return f"{period:%b %Y}"
    if g == "week":
        return f"week of {fmt.day_month(period)}"
    if g == "quarter":
        return f"quarter from {period:%b %Y}"
    return fmt.day_month_year(period)


def in_period(g: str, period: dt.date) -> str:
    """'in Oct 2026', 'in the week of 12 Oct', 'on 12 Oct 2026': a period inside a question."""
    if g in ("week", "quarter"):
        return f"in the {when(g, period)}"
    return f"{'in' if g == 'month' else 'on'} {when(g, period)}"


def span(g: str, a: dt.date, b: dt.date) -> str:
    if a == b:
        return when(g, a)
    if g == "month" and a.year == b.year:
        return f"{a:%b}–{b:%b %Y}"
    return f"{when(g, a)} to {when(g, b)}"


def money(unit: str | None, v: Any) -> str:
    """A figure in its number's unit, by the one formatter: days keep a part of a day (#265)."""
    from othor.briefs import values

    return values.figure(unit, v, "level") if unit != "days" else values.figure(unit, v, "card")


def day_text(d: Decimal, places: int | None = None) -> str:
    """#265 (0.45): a figure in days under 100 keeps its part of a day (`values.days_fine`)."""
    from othor.briefs import values

    return values.days_fine(d, places)


def signed(unit: str | None, d: Decimal) -> str:
    """A change for a table cell: +₹1.21 Cr, −₹1.40 Cr, +2 points (a share, never "+5%"), 0."""
    from othor.briefs import values

    if d == 0:
        return money(unit, d)
    return values.figure(unit, d, "change")


def moved(unit: str | None, d: Decimal) -> str:
    """A change in words, as the guards read a direction: 'up ₹1.21 Cr', 'down ₹1.40 Cr'."""
    if d == 0:
        return "no change"
    size = signed(unit, abs(d)).lstrip("+")
    return ("up " if d > 0 else "down ") + size  # a share's change in points (0.48)


def share(part: Decimal, whole: Decimal) -> str:
    if whole == 0:
        return ""
    if part and abs(part / whole) < Decimal("0.005"):
        return "less than 1%"
    return N.show(N.percent(part / whole))


def _asked_day(raw: str) -> tuple[dt.date, bool]:
    """The date and whether the question named only its month."""
    m = MONTH.match(raw.strip())
    if not m:
        raise Refused("a period is written as YYYY-MM")
    try:
        return dt.date(int(m[1]), int(m[2]), int(m[3] or 1)), not m[3]
    except ValueError as e:
        raise Refused("that isn't a real date") from e


def pick_period(series: dict[dt.date, Decimal], raw: str) -> dt.date | None:
    """The period `raw` names (YYYY-MM-DD: the period containing it; YYYY-MM: the latest period
    starting in that month), else the latest complete one."""
    if not series:
        return None
    days = sorted(series)
    if not raw:
        return days[-1]
    day, month_only = _asked_day(raw)
    if month_only:  # #269 (0.45): a month means the latest stored period that starts in it
        # (a week or a day: stored periods are complete ones), never the week holding the 1st
        # (October's "2026-10" was the week of 28 Sep)
        mine = [d for d in days if (d.year, d.month) == (day.year, day.month)]
        if mine:
            return mine[-1]
    inside = [d for d in days if d <= day]
    if not inside:
        raise Refused(f"there's nothing stored for {raw} yet")
    return inside[-1]


def last_year(g: str, d: dt.date) -> dt.date | None:
    """#272 (0.45): the same period a year back: a week 52 weeks back (it starts on the same
    weekday), the same day, month or quarter a year earlier; None for 29 Feb."""
    if g == "week":
        return d - dt.timedelta(weeks=52)
    try:
        return d.replace(year=d.year - 1)
    except ValueError:
        return None


def year_before(days: list[dt.date], d: dt.date, g: str) -> dt.date | None:
    """The same period last year, when it is stored; never a period near it."""
    t = last_year(g, d)
    return t if t is not None and t in set(days) else None


def when_of(g: str, d: dt.date, other: dt.date) -> str:
    """`when`, with the year for a week or a day in another year than the one it is set against
    ("week of 20 Oct 2025" beside the week of 19 Oct: "week of 27 Oct" read as this October)."""
    if g in ("week", "day") and d.year != other.year:
        return f"week of {fmt.day_month_year(d)}" if g == "week" else fmt.day_month_year(d)
    return when(g, d)


def previous(days: list[dt.date], d: dt.date) -> dt.date | None:
    before = [x for x in sorted(days) if x < d]
    return before[-1] if before else None


def number_provenance(ctx: Ctx, rd: Any, key: str) -> dict[str, Any]:
    """What "How this was worked out" shows (rule 5): the definition, where it reads from, the
    SQL, the checks that tested it, the Business Model version and the run."""
    from othor.ontology import service

    e = _entry(rd, key)
    rec = next((r for r in service.active(ctx.s, ["metric"]) if r.key == key), None)
    g = e.get("grain") or "month"
    queries = e.get("queries") or {}
    sql = queries.get(f"{g}:") or queries.get("as_of:") or ""
    tested: list[str] = []
    if rd.run is not None:
        from othor.engine import sweep_text
        from othor.engine.models import DetectorResult

        res = ctx.s.scalars(
            sa.select(DetectorResult).where(DetectorResult.run_id == rd.run.id)
        ).all()
        tested = sorted(
            {
                sweep_text.name_of(r.detector)
                for r in res
                if any(str(x).split("|", 1)[0] == key for x in (r.series or []))
            }
        )
    return {
        **_provenance(ctx, rd),
        "metric": key,
        "name": str(e.get("name") or (rec.body.get("name") if rec else key)),
        "definition": str((rec.body.get("description") if rec else "") or ""),
        "reads": str(e.get("source_label") or ""),
        "sql": sql,
        "tests": tested[:8],
        "params": {"grain": g, "unit": str(e.get("unit") or "")},
    }


def _findings_on(ctx: Ctx, rd: Any, key: str, value: str | None = None) -> list[dict[str, str]]:
    from othor.engine.models import Finding

    if rd.run is None:
        return []
    q = sa.select(Finding).where(
        Finding.run_id == rd.run.id, Finding.metric == key, Finding.status == "open"
    )
    out = []
    from othor.briefs.scope import viewer_keeps

    for f in ctx.s.scalars(q.order_by(Finding.fingerprint)):
        if value is not None and f.breakdown_value not in (None, value):
            continue
        if not viewer_keeps(rd.spec, "finding", dict(f.body)):
            continue  # a member's own findings only (0.49)
        title = str((f.body.get("text") or {}).get("title") or "")
        if title:
            out.append(
                {
                    "fp": f.fingerprint,
                    "title": title,
                    "url": f"/sweep/finding/{f.fingerprint}?run={rd.run.number}",
                }
            )
    return out


def _band(rd: Any, key: str, g: str, period: dt.date) -> tuple[Decimal, Decimal] | None:
    from othor.briefs.scope import viewer_keeps

    if not viewer_keeps(rd.spec, "total", key):  # the company's band: not a member's part
        return None
    for r in rd.record:
        same = (r.get("metric"), r.get("grain"), r.get("period")) == (key, g, period.isoformat())
        if same and r.get("lower") is not None and r.get("upper") is not None:
            return Decimal(str(r["lower"])), Decimal(str(r["upper"]))
    return None


def _known(rd: Any, key: str, a: dt.date, b: dt.date) -> list[str]:
    from othor.briefs.assemble import _known as known_patterns
    from othor.core import viewing

    # a member: the company's known patterns are its own words, which may name any place (a
    # festival in another region's city), so a member's answer leaves them out (0.49)
    if rd.run is None or viewing.scope() is not None:
        return []
    out = []
    for start, end, label, _ in known_patterns(rd.spec, key, rd.run.run_date):
        if start <= b and end >= a and label not in out:
            out.append(label)
    return out


def _goal_on(ctx: Ctx, rd: Any, key: str) -> dict[str, Any] | None:
    from othor.briefs.scope import viewer_keeps
    from othor.web.ontology_view import goal_rows

    keys = {
        g["key"]
        for g in rd.spec.get("forecast", {}).get("goals", [])
        if g.get("metric") == key and viewer_keeps(rd.spec, "goal", g)
    }
    for row in goal_rows(ctx.s, rd, ctx.today):
        if row["key"] in keys:
            return row
    return None


def _bd_name(rd: Any, by: str) -> str:
    return str((rd.spec.get("breakdowns", {}).get(by) or {}).get("name") or by)


def find_breakdown(rd: Any, want: str) -> str | None:
    """A breakdown's key from its key or name ('product family' → 'product_family'), or None."""
    w = str(want or "").strip().lower()
    if not w:
        return None
    for k, b in rd.spec.get("breakdowns", {}).items():
        names = {k.lower(), k.replace("_", " ").lower(), str(b.get("name") or "").lower()}
        if w in names or w.rstrip("s") in names:
            return str(k)
    return None


def _money_chart_unit(unit: str | None, vals: list[Decimal]) -> tuple[Any, Any]:
    from othor.briefs import values

    scale = values.chart_scale(unit, vals)
    return values.chart_unit(unit, scale), scale


def contribution_chart(
    key: str,
    name: str,
    unit: str | None,
    by_name: str,
    deltas: list[tuple[str, Decimal]],
    total: Decimal,
    now: str,
    prev: str,
) -> dict[str, Any] | None:
    """Each part's change and the total's, as a ChartSpec dict (drawn by render_svg)."""
    from othor.briefs import values
    from othor.charts.spec import Axis, Category, ChartSpec

    if not deltas:
        return None
    # 0.43.2: lakh for changes under a crore (−0.13 Cr drew as "−0.13" with no unit), and each
    # bar says its own money with its unit, by the one money formatter
    cu, scale = _money_chart_unit(unit, [abs(d) for _, d in deltas] + [abs(total)])
    if unit == "inr" and scale is False:
        scale = values.small_money([abs(d) for _, d in deltas] + [abs(total)])
        cu = values.chart_unit(unit, scale)
    said = money_column(unit, [d for _, d in deltas] + [total], signed_=True)
    cats = [
        Category(
            k,
            values.chart_value(unit, d, scale),
            "negative" if d < 0 else "positive" if d > 0 else "neutral",
            label=said[i],
        )
        for i, (k, d) in enumerate(deltas)
    ]
    cats.append(
        Category(
            "Total", values.chart_value(unit, total, scale), "neutral", total=True, label=said[-1]
        )
    )
    spec = ChartSpec(
        id=f"chat:why:{key}:{now}",
        kind="bars_contribution",
        title=f"{name} change by {by_name.lower()} · {now} vs {prev}",
        unit=cu,
        x=Axis("category"),
        categories=tuple(cats),
        alt_text=f"{name} change, {now} vs {prev}: "
        + ", ".join(f"{k} {signed(unit, d)}" for k, d in deltas)
        + f", total {signed(unit, total)}.",
        provenance={"metric_id": key},
    )
    return spec.to_dict()


# --- why_changed ---------------------------------------------------------------------------------


def parts_add_up(e: dict[str, Any]) -> bool:
    """Whether a number's parts' changes add up to its own (#271, 0.46): a sum or a count read
    from a table, or a number made by adding and subtracting others. An average or a rate (one
    number over another) doesn't: two plants' dispatch days don't add up to the total's."""
    if e.get("type") == "base" or e.get("agg"):
        return str(e.get("agg") or "sum") in ("sum", "count")
    return bool(e.get("terms"))


def _why(ctx: Ctx, args: dict[str, Any]) -> Card:
    rec, amb = _one(ctx, "why_changed", str(args["metric"]))
    if amb is not None:
        return amb
    assert rec is not None
    key, name = rec.key, _name(rec)
    rd = _rd(ctx)
    if rd.run is None:
        return Card("why_changed", name, empty=NO_RUN)
    e = _entry(rd, key)
    if not e or e.get("status") not in (None, "active"):
        return Card(
            "why_changed",
            name,
            provenance=_provenance(ctx, rd),
            empty=f"{name} isn't worked out yet, so there's no change to explain.",
            chips=[chips.ask(f"How is {name} worked out?", "definition")],
            data={"needs": key},
        )
    unit, g = e.get("unit"), _grain(e)
    pts = _points(rd, key)
    tot = series(pts, key, g, e, run_date=rd.run.run_date)
    asked = str(args.get("period") or "")
    now = pick_period(tot, asked)
    if now is None:
        return Card("why_changed", name, provenance=_provenance(ctx, rd), empty=NO_RUN)
    days = sorted(tot)
    prev = previous(days, now)
    ly = year_before(days, now, g)
    facts: list[tuple[str, str]] = [(f"{name} · {when(g, now)}", money(unit, tot[now]))]
    data: dict[str, Any] = {"metric": key, "period": now.isoformat(), "unit": unit}
    if prev is not None:
        d = tot[now] - tot[prev]
        facts.append((f"Change on {when(g, prev)}", moved(unit, d)))
        data["change"] = str(d)
    if ly is not None:
        facts.append((f"Change on {when_of(g, ly, now)}", moved(unit, tot[now] - tot[ly])))
    table = None
    chart = None
    focus = {"metric": key, "period": now.isoformat()}
    out_chips: list[dict[str, str]] = []
    best: tuple[str, list[tuple[str, Decimal]]] | None = None
    if prev is not None:
        ents = {k for k, b in rd.spec.get("breakdowns", {}).items() if b.get("entity")}
        cands = []
        for by in e.get("breakdowns") or []:
            parts = all_parts(pts, key, g, by, e, rd.run.run_date)
            ds = [
                (v, ser[now] - ser.get(prev, Decimal(0))) for v, ser in parts.items() if now in ser
            ]
            if ds:
                top = max(abs(d) for _, d in ds)
                cands.append((by in ents, -top, by, ds))
        cands.sort(key=lambda c: (c[0], c[1], c[2]))
        if cands:
            _, _, by, ds = cands[0]
            best = (by, ds)
    if best is not None and prev is not None:
        by, ds = best
        byn = _bd_name(rd, by)
        ds, kept = split_rest(ds)  # #275: the night's rest is never ranked, and comes last
        ds.sort(key=lambda x: (-abs(x[1]), x[0]))
        change = tot[now] - tot[prev]
        falls = [x for x in ds if x[1] < 0]
        gains = [x for x in ds if x[1] > 0]
        if falls:
            v, d = min(falls, key=lambda x: (x[1], x[0]))
            facts.append(("Largest fall", f"{value_name(rd, by, v)} · {moved(unit, d)}"))
            data["largest_fall"] = {"part": value_name(rd, by, v), "change": str(d)}
        if gains:
            v, d = max(gains, key=lambda x: (x[1], x[0]))
            facts.append(("Largest gain", f"{value_name(rd, by, v)} · {moved(unit, d)}"))
            data["largest_gain"] = {"part": value_name(rd, by, v), "change": str(d)}
        parts = all_parts(pts, key, g, by, e, rd.run.run_date)
        top = abs(ds[0][1]) if ds else Decimal(0)
        shown = [x for x in ds[:MAX_PARTS] if abs(x[1]) >= top / 100] or ds[:1]
        rest = [x for x in ds if x not in shown] + kept
        rows = [
            (value_name(rd, by, v), parts[v].get(prev, Decimal(0)), parts[v][now], d)
            for v, d in shown
        ]
        if rest:
            rows.append(
                (
                    rest_label(rd, by, 0 if kept else len(rest)),
                    sum((parts[v].get(prev, Decimal(0)) for v, _ in rest), Decimal(0)),
                    sum((parts[v][now] for v, _ in rest), Decimal(0)),
                    sum((d for _, d in rest), Decimal(0)),
                )
            )
        adds = parts_add_up(e)
        rows.append(("Total" if adds else "Overall", tot[prev], tot[now], change))
        before = money_column(unit, [r[1] for r in rows])
        after = money_column(unit, [r[2] for r in rows])
        delta = money_column(unit, [r[3] for r in rows], signed_=True)
        said = [[r[0], before[i], after[i], delta[i]] for i, r in enumerate(rows)]
        table = {
            "columns": [byn, when(g, prev), when(g, now), "Change"],
            "lines": said[:-1],
            "total": said[-1],
            **({"rest": said[-2][0]} if rest else {}),
        }
        # #271 (0.46): an average's or a rate's parts don't add up to its own change, so no
        # contribution chart (it reads as parts that add) and the card says so plainly
        chart = (
            contribution_chart(
                key,
                name,
                unit,
                byn,
                [(value_name(rd, by, v), d) for v, d in shown[:6]],
                change,
                f"{now:%b}" if g == "month" else when(g, now),
                f"{prev:%b}" if g == "month" else when(g, prev),
            )
            if adds
            else None
        )
        if not adds:
            data["parts_add"] = False
            not_adding = (
                f"{name} is {'an average' if e.get('agg') == 'avg' else 'a rate'}, so each "
                f"{byn.lower()}’s change doesn’t add up to the overall change."
            )
        focus["by"] = by
        data["by"] = by
        others = [b for b in e.get("breakdowns") or [] if b != by]
        real = [x for x in falls if not catch_all(value_name(rd, by, x[0]))]
        if real:  # 0.43.3: never "Is Other's drop a one-off?": a catch-all bucket is no one
            part = value_name(rd, by, real[0][0])
            out_chips.append(
                chips.ask(
                    f"Is {possessive(part)} drop a one-off?",
                    "findings",
                    line=f"Whether Sweep has seen {part} move like this before",
                )
            )
        if others:
            out_chips.append(chips.ask(f"{name} by {_bd_name(rd, others[0]).lower()}", "breakdown"))
    band = _band(rd, key, g, now)
    if band is not None:
        lo, hi = band
        where = "inside" if lo <= tot[now] <= hi else "outside"
        facts.append(("Expected range", f"{where} {money(unit, lo)} to {money(unit, hi)}"))
    lines = []
    if best is not None and prev is not None and not parts_add_up(e):
        lines.append(not_adding)
    late = _after_latest(g, now, asked)
    if late:
        lines.append(late)
    known = _known(rd, key, prev or now, now)
    if known:
        lines.append("Known pattern in this window: " + ", ".join(known) + ".")
    found = _findings_on(ctx, rd, key)
    lines += [f["title"] for f in found[:3]]
    goal = _goal_on(ctx, rd, key)
    if goal is not None:
        facts.append(("Goal", f"{goal['text']} · {goal['track']}"))
        out_chips.append(chips.ask(f"Will we still reach the {name} goal?", "goal_status"))
    if found:
        out_chips.append(chips.open_("Open the finding", found[0]["url"]))
    if ly is not None:  # #267 (0.45): the period it follows, named, so the follow-up keeps it
        out_chips.append(chips.ask(f"Compare {name} {in_period(g, now)} with last year", "compare"))
    out_chips.append(chips.ask(f"How is {name} worked out?", "definition"))
    return Card(
        "why_changed",
        f"Why {name} moved · {when(g, now)}",
        facts=facts,
        lines=lines,
        provenance=number_provenance(ctx, rd, key),
        table=table,
        chart=chart,
        chips=out_chips,
        focus=focus,
        data=data,
    )


register(
    Tool(
        "why_changed",
        "Why a number changed in a period: its change on the last period and on last year, the "
        "breakdown parts that moved it most, the findings on it, whether it sits in its expected "
        "range, known patterns in the window and the goal it affects. `metric`: the number's "
        "name or key; `period`: YYYY-MM (default: the latest).",
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "maxLength": 120},
                "period": {"type": "string", "maxLength": 10},
            },
            "required": ["metric"],
            "additionalProperties": False,
        },
        _why,
    )
)


# --- breakdown -----------------------------------------------------------------------------------


def _after_latest(g: str, latest: dt.date, asked: str) -> str:
    """The plain line when a question asks for a period after the latest one stored (0.43.2: the
    week of 27 Sep was explained as if it were the week of 19 Oct)."""
    from othor.engine import periods

    m = MONTH.match(asked.strip()) if asked else None
    if not m or g not in ("day", "week", "month"):
        return ""
    try:
        day = dt.date(int(m[1]), int(m[2]), int(m[3] or 1))
    except ValueError:
        return ""
    if day <= periods.period_end(latest, g):
        return ""
    said = f"the {when(g, latest)}" if g == "week" else when(g, latest)
    return f"The latest {g} stored is {said}; nothing after it is stored yet."


def _range(
    tot: dict[dt.date, Decimal], a: str, b: str, *, exact_month: bool = False
) -> list[dt.date]:
    if exact_month and tot:
        # A missing month has no average. Don't pick up the preceding month's value.
        first = _asked_day(a)[0].replace(day=1) if a else max(tot)
        last = _asked_day(b)[0].replace(day=1) if b else first
        lo, hi = sorted((first, last))
        return [d for d in sorted(tot) if lo <= d <= hi]
    start = pick_period(tot, a)
    if start is None:
        return []
    if not b:
        return [start]
    end = pick_period(tot, b)
    assert end is not None
    if end < start:
        start, end = end, start
    return [d for d in sorted(tot) if start <= d <= end]


def _sum(series: dict[dt.date, Decimal], days: list[dt.date], kind: str) -> Decimal | None:
    have = [series[d] for d in days if d in series]
    if not have:
        return None
    if kind == "snapshot":  # a balance: the last day's, never added up
        last = max(d for d in days if d in series)
        return series[last]
    return sum(have, Decimal(0))


def breakdown_card(ctx: Ctx, rd: Any, rec: Any, by: str, a: str, b: str = "") -> Card:
    key, name = rec.key, _name(rec)
    e = _entry(rd, key)
    unit, g, kind = e.get("unit"), _grain(e), str(e.get("kind") or "flow")
    pts = _points(rd, key)
    run_date = rd.run.run_date if rd.run is not None else None
    tot = series(pts, key, g, e, run_date=run_date)
    average = e.get("agg") == "avg"
    flow_avg = average and kind == "flow"
    days = _range(tot, a, b, exact_month=flow_avg and g == "month")
    if not days:
        empty = "There's no average stored for that period." if flow_avg else NO_RUN
        return Card("breakdown", name, provenance=_provenance(ctx, rd), empty=empty)
    byn = _bd_name(rd, by)
    parts = all_parts(pts, key, g, by, e, run_date)
    label = span(g, days[0], days[-1])
    card = Card(
        "breakdown",
        f"{name} by {byn.lower()} · {label}",
        provenance=number_provenance(ctx, rd, key),
        chips=[
            chips.ask(f"Why did {name} move in {label}?", "why_changed"),
            chips.ask(f"How is {name} worked out?", "definition"),
        ],
        focus={"metric": key, "period": days[-1].isoformat(), "by": by},
        data={"metric": key, "by": by, "from": days[0].isoformat(), "to": days[-1].isoformat()},
    )
    if flow_avg and b:
        # #369: the stored means have no observation counts. Keep each period independent.
        # Even one stored month in a range shouldn't bring in a comparison from before it.
        card.facts = [(f"{name} · {when(g, d)}", money(unit, tot[d])) for d in days]
        lines = []
        for v, ser in parts.items():
            if not any(d in ser for d in days):
                continue
            cells = [money(unit, ser[d]) if d in ser else "—" for d in days]
            lines.append([value_name(rd, by, v), *cells])
            if len(lines) == MAX_PARTS:
                break
        card.table = {
            "columns": [byn, *(when(g, d) for d in days)],
            "lines": lines,
            "total": ["Overall", *(x for _, x in card.facts)],
        }
        return card
    sums = []
    for v, ser in parts.items():
        x = _sum(ser, days, kind)
        if x is not None:
            sums.append((v, x))
    sums, kept = split_rest(sums)  # #275: the night's rest is never ranked, and comes last
    sums.sort(key=lambda x: (-x[1], x[0]))
    whole = _sum(tot, days, kind) or Decimal(0)
    shown, rest = sums[:MAX_PARTS], sums[MAX_PARTS:] + kept
    rows = [(value_name(rd, by, v), x) for v, x in shown]
    if rest and not average:
        rows.append(
            (rest_label(rd, by, 0 if kept else len(rest)), sum((x for _, x in rest), Decimal(0)))
        )
    col = money_column(unit, [x for _, x in rows] + [whole])
    if average:
        card.table = {
            "columns": [byn, name],
            "lines": [[v, col[i]] for i, (v, _) in enumerate(rows)],
            "total": ["Overall", col[-1]],
        }
    else:
        card.table = {
            "columns": [byn, name, "Share"],
            "lines": [[v, col[i], share(x, whole)] for i, (v, x) in enumerate(rows)],
            "total": ["Total", col[-1], ""],
            **({"rest": rows[-1][0]} if rest else {}),
        }
    prev_days = None
    if len(days) == 1:
        p = previous(sorted(tot), days[0])
        prev_days = [p] if p else None
    facts: list[tuple[str, str]] = [(f"{name} · {label}", money(unit, whole))]
    if sums:
        facts.append(
            (
                f"Largest {byn.lower()}",
                f"{value_name(rd, by, sums[0][0])} · {money(unit, sums[0][1])}",
            )
        )
    if prev_days:
        pw = _sum(tot, prev_days, kind)
        if pw is not None:
            facts.append((f"Change on {when(g, prev_days[0])}", moved(unit, whole - pw)))
    card.facts = facts
    return card


def _compiles(ctx: Ctx, changes: list[dict[str, Any]], key: str, by: str) -> tuple[bool, str]:
    """A dry run of the compiler on today's records with `changes` (nothing written): whether
    number `key` would then be worked out by `by`, and if not, why in plain words."""
    from othor.ontology import service
    from othor.ontology.compiler.api import company_settings
    from othor.ontology.compiler.build import compile_records
    from othor.ontology.compiler.catalog import load_catalog
    from othor.ontology.compiler.render import CompileError

    records = {(r.type, r.key): dict(r.body) for r in service.active(ctx.s)}
    for c in changes:
        if c.get("op", "put") == "put":
            records[(str(c["type"]), str(c["key"]))] = dict(c["body"])
        else:
            records.pop((str(c["type"]), str(c["key"])), None)
    try:
        doc = compile_records(
            records,
            load_catalog(ctx.s),
            company_settings(ctx.company),
            service.current_number(ctx.s) + 1,
        )
    except CompileError as e:
        log_reason = str(e).split("\n", 1)[0]
        return False, f"it can't be worked out that way yet ({log_reason})"
    m = doc.get("metrics", {}).get(key) or {}
    if m.get("status") not in (None, "active") or by not in (m.get("breakdowns") or []):
        return False, "the night couldn't work it out from the tables it reads"
    return True, ""


def add_breakdown_draft(ctx: Ctx, rd: Any, rec: Any, by: str) -> dict[str, Any] | None:
    """The draft that adds breakdown `by` to number `rec`, checked by code: the breakdown is in
    the Business Model, its column is scanned and not personal, and a dry run of the compiler
    on today's records with the change works the number out by it (nothing is written). A
    number built from others gets the formula one of its breakdowns already uses, and each part
    that is split by an allocation rule (credit notes by an invoice's lines) is split the same
    way for the new breakdown. None when there's nothing code could draft."""
    from othor.chat.tools_registry import Draft
    from othor.ontology import service
    from othor.ontology.compiler.build import _refs
    from othor.ontology.compiler.catalog import load_catalog

    b = next((r for r in service.active(ctx.s, ["breakdown"]) if r.key == by), None)
    body = dict(rec.body)
    if b is None or by in (body.get("breakdowns") or []):
        return None
    bb = dict(b.body or {})
    col = bb.get("column")
    tables = {
        (str(t.get("source")), str(t.get("schema")), str(t.get("table")))
        for t in [body.get("table")] + [r.body.get("table") for r in _numbers(ctx)]
        if isinstance(t, dict)
    }
    cat = load_catalog(ctx.s)
    for src, sch, _ in sorted(tables):
        info = cat.table(src, sch, str(bb.get("table") or ""))
        if info is not None and col and str(col).lower() in info.columns:
            if info.columns[str(col).lower()].personal:
                return None  # rule 3: a personal column is never used, not even in a draft
            reads = f"{src} › {info.name}.{col}"
            break
    else:
        reads = f"{bb.get('table')}.{col}" if bb.get("table") and col else ""
    numbers = {r.key: r for r in _numbers(ctx)}
    rules = [r for r in service.active(ctx.s, ["rule"]) if r.body.get("kind") == "allocation"]
    candidates: list[tuple[list[dict[str, Any]], list[str]]] = []
    if not body.get("formula"):
        candidates.append(
            (
                [
                    {
                        "op": "put",
                        "type": "metric",
                        "key": rec.key,
                        "body": {**body, "breakdowns": [*body.get("breakdowns", []), by]},
                    }
                ],
                [],
            )
        )
    else:
        forms = [(x, f) for x, f in sorted((body.get("breakdown_formulas") or {}).items())]
        forms.append(("", body["formula"]))
        for like, formula in forms:
            changes: list[dict[str, Any]] = []
            split: list[str] = []
            for ref in dict.fromkeys(str(n["metric"]) for n in _refs(formula)):
                part = numbers.get(ref)
                if part is None:
                    break
                pb = dict(part.body)
                if by in (pb.get("breakdowns") or []):
                    continue
                for r in rules:
                    if r.body.get("metric") == ref and r.body.get("breakdown") == like:
                        mirror = {**r.body, "breakdown": by}
                        mirror["text"] = (
                            f"Split by {_bd_name(rd, by).lower()} the same way as by "
                            f"{_bd_name(rd, like).lower()}"
                        )
                        changes.append(
                            {
                                "op": "put",
                                "type": "rule",
                                "key": f"{r.key}_{by}"[:80],
                                "body": mirror,
                            }
                        )
                        split.append(_name(part))
                changes.append(
                    {
                        "op": "put",
                        "type": "metric",
                        "key": ref,
                        "body": {**pb, "breakdowns": [*pb.get("breakdowns", []), by]},
                    }
                )
            else:
                after = {**body, "breakdowns": [*body.get("breakdowns", []), by]}
                if like:
                    after["breakdown_formulas"] = {
                        **(body.get("breakdown_formulas") or {}),
                        by: formula,
                    }
                changes.append({"op": "put", "type": "metric", "key": rec.key, "body": after})
                candidates.append((changes, split if not like else [*split, f"like {like}"]))
    why = "there's no way code could find to work it out yet"
    for changes, split in candidates:
        ok, why = _compiles(ctx, changes, rec.key, by)
        if not ok:
            continue
        names = [_bd_name(rd, x).lower() for x in body.get("breakdowns") or []]
        new = _bd_name(rd, by).lower()
        rows = [("Broken down by", ", ".join(names) or "nothing yet", ", ".join([*names, new]))]
        if reads:
            rows.append(("Reads", "", reads))
        shared = [x for x in split if not x.startswith("like ")]
        like = next((x[5:] for x in split if x.startswith("like ")), "")
        if shared and like:
            rows.append(
                (", ".join(shared), "", f"split as {_bd_name(rd, like).lower()} already is")
            )
        rows.append(("First figures", "", "after tonight's run"))
        return Draft(
            kind="add_breakdown",
            title=f"Change to {_name(rec)}",
            rows=rows,
            lead=f"I can add {new} to {_name(rec)} so it's worked out every night from now on:",
            first="after tonight's run",
            changes=changes,
            version=service.current_number(ctx.s),
        ).as_json()
    del why
    return None


def plural(word: str) -> str:
    """'regions', 'product families', 'customers' (a breakdown's name, plainly)."""
    w = str(word).strip().lower()
    if w.endswith("s"):
        return w
    if w.endswith("y") and len(w) > 1 and w[-2] not in "aeiou":
        return w[:-1] + "ies"
    return w + "s"


def not_yet(ctx: Ctx, rd: Any, rec: Any, want: str, by: str | None, a: str, b: str) -> Card:
    """Plan 6e, as the 1 Dec live check asked (0.43.2): a breakdown the night doesn't work out
    for this number. The total for the periods asked comes first (October against September,
    computed), then the honest limit ("By region I can't split it yet."), then the draft that
    adds the breakdown when code can check it. Another number's breakdown is never shown in its
    place (it padded the answer with Active customers by region)."""
    key, name = rec.key, _name(rec)
    e = _entry(rd, key)
    unit, g = e.get("unit"), _grain(e)
    run_date = rd.run.run_date if rd.run is not None else None
    tot = series(_points(rd, key), key, g, e, run_date=run_date)
    flow_avg = e.get("agg") == "avg" and (e.get("kind") or "flow") == "flow"
    try:
        days = _range(tot, a, b, exact_month=flow_avg and g == "month")
    except Refused:
        days = _range(tot, "", "") if tot else []
    now: dt.date | None = None
    prev: dt.date | None = None
    if len(days) == 2:  # two periods asked: the later against the earlier
        now, prev = days[-1], days[0]
    elif len(days) == 1:  # one period: against the one before
        now, prev = days[0], previous(sorted(tot), days[0])
    other_num = None
    if by is not None:
        for k, m in rd.spec.get("metrics", {}).items():
            if (
                k != key
                and by in (m.get("breakdowns") or [])
                and m.get("status") in (None, "active")
            ):
                other_num = k
                break
    nice = _bd_name(rd, by) if by else want
    limit = f"By {nice.lower()} I can't split it yet."
    facts: list[tuple[str, str]] = []
    table = None
    title, shown = name, ""
    if flow_avg and b and days:
        shown = span(g, days[0], days[-1])
        title = f"{name} · {shown}"
        facts = [(f"{name} · {when(g, d)}", money(unit, tot[d])) for d in days]
        table = {
            "columns": [name, *(when(g, d) for d in days)],
            "lines": [[f"All {plural(nice)}", *(x for _, x in facts)]],
            "total": None,
        }
        lead = f"Here are the averages for {name} by {g}. {limit}"
    elif now is not None and prev is not None:
        d = tot[now] - tot[prev]
        col = money_column(unit, [tot[prev], tot[now]])
        delta = money_column(unit, [d], signed_=True)[0]
        facts = [
            (f"{name} · {when(g, now)}", col[1]),
            (f"{name} · {when(g, prev)}", col[0]),
            (f"Change on {when(g, prev)}", moved(unit, d)),
        ]
        table = {
            "columns": [name, when(g, prev), when(g, now), "Change"],
            "lines": [[f"All {plural(nice)}", col[0], col[1], delta]],
            "total": None,
        }
        title = f"{name} · {when(g, now)} against {when(g, prev)}"
        shown = f"{when(g, now)} against {when(g, prev)}"
        lead = (
            f"{name} was {col[1]} in {when(g, now)}, against {col[0]} in {when(g, prev)}. {limit}"
        )
    elif now is not None or days:
        lab = when(g, now) if now is not None else span(g, days[0], days[-1])
        whole = (
            tot[now]
            if now is not None
            else _sum(tot, days, str(e.get("kind") or "flow")) or Decimal(0)
        )
        v = money(unit, whole)
        facts = [(f"{name} · {lab}", v)]
        table = {
            "columns": [name, lab],
            "lines": [[f"All {plural(nice)}", v]],
            "total": None,
        }
        title, shown = f"{name} · {lab}", lab
        lead = f"{name} was {v} in {lab}. {limit}"
    else:
        lead = f"I don't have {name} by {nice.lower()} yet."
    why = (
        f"“{nice}” is a breakdown of {_name_of(rd, other_num)}, not of {name}, and "
        "the night works out each number by its own breakdowns only."
        if other_num
        else f"“{nice}” isn't a breakdown the night works out for {name} yet."
    )
    draft = add_breakdown_draft(ctx, rd, rec, by) if by else None
    out_chips: list[dict[str, str]] = []
    own = sorted(e.get("breakdowns") or [])
    if own:
        bn = _bd_name(rd, own[0]).lower()
        out_chips.append(
            chips.ask(f"{name} by {bn}", "breakdown", line=f"Split by {bn}, as it is stored")
        )
    if not draft:
        out_chips.append(
            chips.open_(
                "Tell Othor AI where it comes from",
                "/ontology?panel=othor&subject=ontology",
                line="The Business Model chat",
            )
        )
    out_chips.append(
        chips.ask(f"How is {name} worked out?", "definition", line="What it counts and reads")
    )
    return Card(
        "breakdown",
        title,
        facts=facts,
        provenance=number_provenance(ctx, rd, key),
        table=table,
        chips=out_chips,
        draft=draft,
        focus={"metric": key, **({"period": now.isoformat()} if now else {})},
        data={
            "metric": key,
            "not_yet": {
                "metric": key,
                "name": name,
                "want": nice,
                "by": by,
                "span": shown,
                "why": why,
                "lead": lead,
                "kicker": f"{name} · {shown}" if shown else name,
                "more": [],
            },
        },
    )


def _name_of(rd: Any, key: str | None) -> str:
    return str((rd.spec.get("metrics", {}).get(key or "") or {}).get("name") or key or "")


def _span_days(rd: Any, key: str, a: str, b: str) -> tuple[dt.date, dt.date]:
    e = _entry(rd, key)
    g = _grain(e)
    run_date = rd.run.run_date if rd.run is not None else None
    days = _range(series(_points(rd, key), key, g, e, run_date=run_date), a, b)
    return days[0], days[-1]


def _breakdown(ctx: Ctx, args: dict[str, Any]) -> Card:
    rec, amb = _one(ctx, "breakdown", str(args["metric"]))
    if amb is not None:
        return amb
    assert rec is not None
    rd = _rd(ctx)
    if rd.run is None:
        return Card("breakdown", _name(rec), empty=NO_RUN)
    e = _entry(rd, rec.key)
    if not e or e.get("status") not in (None, "active"):
        return Card(
            "breakdown",
            _name(rec),
            empty=f"{_name(rec)} isn't worked out yet.",
            chips=[chips.ask(f"How is {_name(rec)} worked out?", "definition")],
        )
    want = str(args["by"])
    by = find_breakdown(rd, want)
    a, b = str(args.get("period") or ""), str(args.get("until") or "")
    if by is None or by not in (e.get("breakdowns") or []):
        return not_yet(ctx, rd, rec, want, by, a, b)
    return breakdown_card(ctx, rd, rec, by, a, b)


register(
    Tool(
        "breakdown",
        "One number by one of its breakdowns (region, customer, plant…) for a period or a range "
        "of periods, with shares except for averages. Flow averages are shown per period. "
        "A breakdown the night doesn't work out for that number says so, shows what is stored, "
        "and drafts the change that adds it. `period` and `until`: YYYY-MM (default: the latest "
        "period).",
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "maxLength": 120},
                "by": {"type": "string", "maxLength": 80},
                "period": {"type": "string", "maxLength": 10},
                "until": {"type": "string", "maxLength": 10},
            },
            "required": ["metric", "by"],
            "additionalProperties": False,
        },
        _breakdown,
    )
)


# --- compare -------------------------------------------------------------------------------------


def _compare(ctx: Ctx, args: dict[str, Any]) -> Card:
    rec, amb = _one(ctx, "compare", str(args["metric"]))
    if amb is not None:
        return amb
    assert rec is not None
    key, name = rec.key, _name(rec)
    rd = _rd(ctx)
    if rd.run is None:
        return Card("compare", name, empty=NO_RUN)
    e = _entry(rd, key)
    unit, g = e.get("unit"), _grain(e)
    pts = _points(rd, key)
    tot = series(pts, key, g, e, run_date=rd.run.run_date)
    want_by = str(args.get("by") or "")
    by_key = find_breakdown(rd, want_by) if want_by else None
    if want_by and (by_key is None or by_key not in (e.get("breakdowns") or [])):
        # 0.43.2: a breakdown this number doesn't have: the totals first, then the honest limit
        return not_yet(
            ctx, rd, rec, want_by, by_key, str(args.get("a") or ""), str(args.get("b") or "")
        )
    a = pick_period(tot, str(args.get("a") or ""))
    if a is None:
        return Card("compare", name, empty=NO_RUN)
    # #272 (0.45): no `b`, or a `b` that names last year's month around it ("2025-10"), is the
    # same period last year: compared if stored, else said plainly; never a period near it
    ly = last_year(g, a)
    raw_b = str(args.get("b") or "")
    b = None
    if raw_b:
        m = MONTH.match(raw_b.strip())
        named = False
        if ly is not None and m is not None:
            if m[3]:  # a date within a week and a half of it: that week, a day off
                with contextlib.suppress(ValueError):
                    named = abs((dt.date(int(m[1]), int(m[2]), int(m[3])) - ly).days) <= 10
            else:  # last year's month around it
                named = int(m[1]) == ly.year and abs(int(m[2]) - ly.month) <= 1
        b = ly if named else pick_period(tot, raw_b)
    else:
        b = ly
    if b is not None and b == ly and b not in tot:
        return Card(
            "compare",
            name,
            provenance=_provenance(ctx, rd),
            empty=f"Last year's {when_of(g, b, a)} isn't in your data yet.",
            chips=[chips.ask(f"Why did {name} move in {when(g, a)}?", "why_changed")],
            focus={"metric": key, "period": a.isoformat()},
            data={"metric": key, "a": a.isoformat()},
        )
    if b is None or b == a:
        return Card(
            "compare",
            name,
            provenance=_provenance(ctx, rd),
            empty=f"There's only one period of {name} stored, so there's nothing to compare.",
        )
    d = tot[a] - tot[b]
    facts = [
        (f"{name} · {when(g, a)}", money(unit, tot[a])),
        (f"{name} · {when_of(g, b, a)}", money(unit, tot[b])),
        (f"Change on {when_of(g, b, a)}", moved(unit, d)),
    ]
    if tot[b] != 0:
        facts.append(
            (
                "Change in percent",
                ("up " if d > 0 else "down " if d < 0 else "") + share(abs(d), abs(tot[b])),
            )
        )
    table = None
    by = find_breakdown(rd, str(args.get("by") or "")) if args.get("by") else None
    if by and by in (e.get("breakdowns") or []):
        parts = all_parts(pts, key, g, by, e, rd.run.run_date)
        ones, kept = split_rest(
            [(v, ser.get(b, Decimal(0)), ser.get(a, Decimal(0))) for v, ser in parts.items()]
        )  # #275: the night's rest comes last, never ranked among the parts
        ls = sorted(ones, key=lambda x: (-abs(x[2] - x[1]), x[0]))[:MAX_PARTS] + kept
        rows = [(value_name(rd, by, v), x, y) for v, x, y in ls] + [("Total", tot[b], tot[a])]
        c1 = money_column(unit, [r[1] for r in rows])
        c2 = money_column(unit, [r[2] for r in rows])
        c3 = money_column(unit, [r[2] - r[1] for r in rows], signed_=True)
        said = [[r[0], c1[i], c2[i], c3[i]] for i, r in enumerate(rows)]
        table = {
            "columns": [_bd_name(rd, by), when_of(g, b, a), when(g, a), "Change"],
            "lines": said[:-1],
            "total": said[-1],
            **({"rest": rest_label(rd, by)} if kept else {}),
        }
    return Card(
        "compare",
        f"{name} · {when(g, a)} against {when_of(g, b, a)}",
        facts=facts,
        provenance=number_provenance(ctx, rd, key),
        table=table,
        chips=[
            chips.ask(f"Why did {name} move in {when(g, a)}?", "why_changed"),
            chips.ask(f"How is {name} worked out?", "definition"),
        ],
        focus={"metric": key, "period": a.isoformat(), **({"by": by} if by else {})},
        data={"metric": key, "a": a.isoformat(), "b": b.isoformat(), "change": str(d)},
    )


register(
    Tool(
        "compare",
        "One number in two periods side by side, with the change and the change in percent; "
        "`by` adds each part of one breakdown. `a`: YYYY-MM (default: the latest); `b`: YYYY-MM "
        "(default: the same period last year).",
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string", "maxLength": 120},
                "a": {"type": "string", "maxLength": 10},
                "b": {"type": "string", "maxLength": 10},
                "by": {"type": "string", "maxLength": 80},
            },
            "required": ["metric"],
            "additionalProperties": False,
        },
        _compare,
    )
)


# --- definition ----------------------------------------------------------------------------------


def _who(ctx: Ctx, rec: Any) -> str:
    from othor.web.ontology_view import cited

    return cited(ctx.s, rec.source_ref, rec.created_at, by=rec.created_by)


def _definition(ctx: Ctx, args: dict[str, Any]) -> Card:
    from othor.ontology import service

    rec, amb = _one(ctx, "definition", str(args["metric"]))
    if amb is not None:
        return amb
    assert rec is not None
    key, name, b = rec.key, _name(rec), rec.body
    rd = _rd(ctx)
    e = _entry(rd, key)
    facts: list[tuple[str, str]] = []
    if b.get("description"):
        facts.append(("Counts", str(b["description"])))
    if b.get("status") == "needs_source":
        facts.append(("Needs", str(b.get("needs") or "a source to read from")))
    elif e.get("source_label"):
        facts.append(("Reads", str(e["source_label"])))
    if b.get("formula"):
        parts = sorted(set(e.get("components") or []))
        if parts:
            facts.append(("Worked out from", ", ".join(_name_of(rd, p) for p in parts)))
    bds = [_bd_name(rd, x).lower() for x in b.get("breakdowns") or []]
    if bds:
        facts.append(("Broken down by", ", ".join(bds)))
    facts.append(("Set by", _who(ctx, rec)))
    rules = [
        r
        for r in service.active(ctx.s, ["rule"])
        if key in (r.body.get("applies_to") or []) or key in (r.body.get("over") or [])
    ]
    lines = [f"{r.body.get('text') or r.key} · {_who(ctx, r)}" for r in rules[:6]]
    v = service.current_number(ctx.s)
    facts.append(("Business Model", f"version {v}"))
    out_chips = []
    if b.get("status") == "needs_source":
        out_chips.append(chips.ask(f"Link {name} to the table it needs", "definition"))
        out_chips.append(chips.open_("Open the number", f"/ontology?metric={key}"))
    else:
        out_chips.append(chips.ask(f"Why did {name} move?", "why_changed"))
        out_chips.append(chips.open_("Open the number", f"/ontology?metric={key}"))
    return Card(
        "definition",
        f"How {name} is worked out",
        facts=facts,
        lines=["Rules it follows:", *lines] if lines else [],
        provenance=number_provenance(ctx, rd, key) if rd.run is not None else {"metric": key},
        chips=out_chips,
        focus={"metric": key},
        data={"metric": key, "needs": b.get("status") == "needs_source"},
    )


register(
    Tool(
        "definition",
        "How a number is worked out: what it counts in plain words, the source and table it "
        "reads, the numbers it is built from, its breakdowns, the rules it follows, and who set "
        "each part (Othor AI's suggestion the owner applied, or the owner's own), with the "
        "Business Model version.",
        {
            "type": "object",
            "properties": {"metric": {"type": "string", "maxLength": 120}},
            "required": ["metric"],
            "additionalProperties": False,
        },
        _definition,
    )
)


# --- goal_status ---------------------------------------------------------------------------------


def _goal_status(ctx: Ctx, args: dict[str, Any]) -> Card:
    from othor.web.ontology_view import goal_rows

    rd = _rd(ctx)
    rows = goal_rows(ctx.s, rd, ctx.today) if rd.spec else []
    if not rows:
        return Card(
            "goal_status",
            "Your goals",
            empty="There's no goal yet.",
            chips=[chips.open_("Add a goal", "/ontology?panel=othor&subject=ontology:goal")],
        )
    want = str(args.get("goal") or "").strip().lower()
    if want:
        rec, _ = resolve(ctx, want)
        mkey = {g["key"]: g.get("metric") for g in rd.spec.get("forecast", {}).get("goals", [])}
        hits = [
            r
            for r in rows
            if want in r["key"].lower()
            or want in r["text"].lower()
            or (rec is not None and mkey.get(r["key"]) == rec.key)
        ]
        rows = hits or rows
    if len(rows) > 1 and not want:
        return Card(
            "goal_status",
            "Your goals",
            facts=[(r["text"], r["track"]) for r in rows[:6]],
            provenance=_provenance(ctx, rd),
            chips=[chips.open_("Open the goals", "/ontology#goals")],
        )
    g = rows[0]
    metric = next(
        (
            x.get("metric")
            for x in rd.spec.get("forecast", {}).get("goals", [])
            if x["key"] == g["key"]
        ),
        None,
    )
    facts = [("Goal", g["text"]), ("Where it's heading", g["track"])]
    if g.get("briefs"):
        facts.append(("In briefs", g["briefs"]))
    facts.append(("Set by", g["source"]))
    out_chips = []
    if metric:
        out_chips.append(chips.ask(f"Why did {_name_of(rd, metric)} move?", "why_changed"))
    out_chips.append(chips.open_("Open the goal", g["href"]))
    return Card(
        "goal_status",
        g["text"],
        facts=facts,
        provenance={
            **(number_provenance(ctx, rd, metric) if metric and rd.run else _provenance(ctx, rd))
        },
        chips=out_chips,
        focus={"metric": metric} if metric else {},
        data={"goal": g["key"], "state": g["state"]},
    )


register(
    Tool(
        "goal_status",
        "Where a goal is heading: its target and period, the state (on track, at risk, off "
        "track, reached), the chance of meeting it and where the number is heading. `goal`: the "
        "goal's key, its number's name, or words from it (default: every goal).",
        {
            "type": "object",
            "properties": {"goal": {"type": "string", "maxLength": 120}},
            "additionalProperties": False,
        },
        _goal_status,
    )
)
