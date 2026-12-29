# SPDX-License-Identifier: Apache-2.0
"""What's ahead (v0.19, M19.4): one row per headline number in every brief, built by code from
the forecast step's v2 results (`forecasts.json`: v2, goals_v2, parts, known_ahead, changes,
track, abstain). Pure: no model; replayed with the brief.

Plain words on the surface (owner's focus from v0.2): a sentence and a small chart, or a plain
reason to say nothing. How sure (the test record) and the technical detail (method, the 80%
range's ends, the calibration, the scores) sit behind the sentence's (i), in `confidence` and
`depth` (`about`); a weak forecast ends its sentence with a plain warning (`weak`, 0.42).

- A number with a goal looks to its goal (a fiscal-year total: "FY27"); otherwise its own
  grain's next period (owner, 15 Nov 2026: next month for a monthly number).
- A number with no forecast says why instead (`ABSTAIN`); from brief rules 20 (#327) also what
  that means and what happens next (`WHY_MORE`), behind its own (i).
- Every figure in a sentence is a computed value, formatted by `values` (the one formatter).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from othor.briefs import rules, values
from othor.core import fmt
from othor.core.numbers import N
from othor.engine.store import Point

WORDS = {"high": "Reliable", "medium": "Fair", "low": "Rough"}
# 0.42 (owner, 27 Nov 2026): the row shows no confidence word. A weak forecast says so at the end
# of its sentence instead; where an (i) can't open (read-only link, PDF, email) its test record
# follows in one small line. Only "low" (under 60% inside its range, or a typical error over 25%:
# othor.engine.forecast.confidence) is weak; "medium" and "high" add nothing.
WEAK = {"low": "a rough estimate"}

METHOD_WORDS = {
    "ETS(A,N,N)": "follows the recent level",
    "ETS(A,A,N)": "follows the trend",
    "ETS(A,Ad,N)": "follows the trend, easing off",
    "ETS(A,N,A)": "follows the season",
    "ETS(A,Ad,A)": "follows the season and the trend",
    "naive": "repeats the last period",
    "seasonal-naive": "repeats the same period last year",
}

# no colon inside: the brief prints "<number>: <reason>" (rules 8, 100-night test, 30 Nov 2026).
# Rules 20 (#327): a definition change holds a number back for a few of its own periods
# (`DEFINITION_PERIODS`), months for a monthly number, so its reason says which.
ABSTAIN = {
    "short_history": "Not enough history yet to forecast it",
    "source_stale": "Waiting for {sources} to update",
    "too_wide": "Too uncertain to call right now, as its range is too wide",
    "definition_changed": "Its definition changed recently, so forecasts return in a few {periods}",
    "no_monthly_forecast": "Forecast weekly only, as no forecast reaches its goal date yet",
    # rules 11 (0.47.2, the ABG demo run #0329): the chosen method only repeats the last value,
    # so its "forecast" was the last actual to the digit and read as if nothing was forecast
    "naive": "No trusted forecast yet, as nothing tested did better than repeating its last value",
}
ABSTAIN_19 = {  # as rules 8–19 wrote them (replay)
    "short_history": "Not enough history yet to forecast it",
    "source_stale": "Waiting for {sources} to update",
    "too_wide": "Too uncertain to call right now, as its range is too wide",
    "definition_changed": "Its definition changed recently, so forecasts return in a few weeks",
    "no_monthly_forecast": "Forecast weekly only, as no forecast reaches its goal date yet",
    "naive": "No trusted forecast yet, as nothing tested did better than repeating its last value",
}
ABSTAIN_7 = {  # as rules 1–7 wrote them (replay)
    "short_history": "Not enough history yet to forecast it",
    "source_stale": "Waiting for {sources} to update",
    "too_wide": "Too uncertain to call right now: its range is too wide",
    "definition_changed": "Its definition changed recently: forecasts return in a few weeks",
    "no_monthly_forecast": "Forecast weekly only: no forecast reaches its goal date yet",
}

# brief rules 20 (public issue #327, 25 Dec 2026): a reason alone ("No trusted forecast yet, …")
# told a reader on a phone neither why nor what happens next. What a reason means and what
# happens next, in plain words, are kept with the row (`why_more`), behind its (i) on the page
# and the read-only link. The email and the PDF show the reason alone, so they stay short
# (owner, 29 Dec 2026). Only for the reason really behind the row.
# Three rows read as short history but may not be, so they get none: a goal's own reason
# (`period_over`, `no_band`: its period or date may have passed), a number the forecast step
# never had on its list (`_listed`), and a listed one with a method tested on the series its
# forecast comes in, or with the periods a method is always tested from (`_young`), which may
# have no forecast for another cause. A weekly-only goal's (`no_monthly_forecast`) never reaches
# a row, as its goal is set aside. No figures, and no source's key: a stale number names its
# sources in a sentence (`_sources`), and what happens next names the page they are managed on.
WHY_MORE = {
    "short_history": (
        "Othor AI tests a forecast on the number’s own past before showing it, and this number "
        "doesn’t have enough past yet.",
        "Forecasts start on their own as more {periods} of data come in.",
    ),
    "source_stale": (
        "Othor AI couldn’t read this number’s data last night, so a forecast would start from "
        "old figures.",
        "The forecast is worked out again on the first night the data is read. If it stays this "
        "way, ask whoever manages Data sources in Othor AI.",
    ),
    "too_wide": (
        "The range it would most likely fall in is too wide to tell you much, as happens when a "
        "number swings a lot or sits close to zero.",
        "The forecast is worked out again every night and shows once that range narrows.",
    ),
    "definition_changed": (
        "How this number is worked out changed recently, so Othor AI holds back its forecast for "
        "a few {periods} after the change.",
        "Forecasts return on their own after that.",
    ),
    "naive": (
        "A forecast here would only repeat its last figure, so Othor AI shows none. That happens "
        "when a number wanders with no pattern, or stays the same for {periods} at a time.",
        "Othor AI tests it again every night and shows a forecast once one does clearly better.",
    ),
}
PERIODS = {"week": "weeks", "month": "months"}


def _own_grain(m: dict[str, Any], grain: str) -> str:
    """The grain a number's forecast comes in: the row's own, unless the number isn't forecast at
    that grain. A monthly snapshot is forecast monthly only: it shows its weekly row while it has
    no monthly rows yet, but its forecast returns in months."""
    from othor.engine.forecast.store import grains

    own = grains(m)
    return grain if grain in own else own[0]


def _periods(m: dict[str, Any], grain: str) -> str:
    """The periods a number's forecast comes in, in words (`_own_grain`)."""
    return PERIODS.get(_own_grain(m, grain), "weeks")


def _why_more(why: str, slots: dict[str, str]) -> dict[str, str]:
    means, then = WHY_MORE[why]
    return {"means": means.format(**slots), "next": then.format(**slots)}


def about_why(row: dict[str, Any]) -> list[tuple[str, str]]:
    """What a number with no forecast holds behind its (i) (rules 20, #327): what its reason means
    and what happens next. Read from the stored row; an issue made before has none."""
    more = row.get("why_more") or {}
    labels = (("means", "What it means"), ("next", "What happens next"))
    return [(label, str(more[k])) for k, label in labels if more.get(k)]


def _name(spec: dict[str, Any], metric: str) -> str:
    return str((spec.get("metrics", {}).get(metric) or {}).get("name") or metric)


def _unit(spec: dict[str, Any], metric: str) -> str | None:
    return (spec.get("metrics", {}).get(metric) or {}).get("unit")


LAKH = fmt.LAKH  # lakh metres on a chart sealed before figure style 7


def _one(unit: str | None, v: Any, like: Any = None, *, among: tuple[Any, ...] = ()) -> str:
    """One figure of What's ahead: the one formatter's (`values.ahead_value`); `among`, the
    figures it is shown with (its range), which share its money unit (#316)."""
    if among:
        return values.ahead_value(unit, v, like=like, among=among)
    return values.ahead_value(unit, v, like=like)


def group(g: dict[str, Any]) -> tuple[Any, ...]:
    """A goal's projection and its likely range: one group of figures, one money unit (#316)."""
    return (g.get("projection"), g.get("p10"), g.get("p90"))


def _band(unit: str | None, lo: Any, hi: Any, *, among: tuple[Any, ...] = ()) -> str:
    """A range of What's ahead: the one formatter's (`values.ahead_band`)."""
    if among:
        return values.ahead_band(unit, lo, hi, among=among)
    return values.ahead_band(unit, lo, hi)


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _fy(by: dt.date) -> str:
    return f"FY{by.year % 100:02d}"


def _period_word(grain: str, period: dt.date, today: dt.date | None = None) -> str:
    if grain == "month":
        return f"in {period:%b}"
    if grain == "week":
        from othor import figures

        if today is not None and figures.is_this_week(period, today):
            return "this week"
        return f"in the week of {fmt.day_month(period)}"
    return f"on {fmt.day_month(period)}"


def repeats_last(doc: dict[str, Any], series: str) -> bool:
    """The series' chosen method only repeats its last value (the plain baseline won because no
    method beat it): no trusted forecast, said so rather than shown as one (rules 11)."""
    return ((doc.get("selection") or {}).get(series) or {}).get("method") == "naive"


def _rows_v2(doc: dict[str, Any], series: str) -> list[dict[str, Any]]:
    return sorted(
        (r for r in doc.get("rows", []) if r["series"] == series and not r.get("reconstructed")),
        key=lambda r: r["period"],
    )


def _listed(doc: dict[str, Any], metric: str) -> bool:
    """Whether the forecast step had this number on its list: it keeps the definition of each
    one (`definitions`), forecast or not. The list is the Ontology's headline and goal numbers and
    the headline numbers of the briefs the run knew (their first confirmed numbers when none is
    chosen), and a new brief's first issue is made on Create from the last run's files
    (`first_issue.at_creation`). A headline number of its own that wasn't on the list has no
    forecast and no reason there, whatever its history."""
    return metric in (doc.get("definitions") or {})


def _young(
    doc: dict[str, Any], points: list[Point], m: dict[str, Any], metric: str, grain: str
) -> bool:
    """Whether a number with no forecast and no reason is taken as short of history: the forecast
    step tested no method on it, kept no other reason for it, and it has fewer periods of its own
    than the count from which a method is always tested when nothing else is in the way. That is
    the periods the plain baseline starts from (`MIN_POINTS`, or a year once a monthly number is
    tested against the same month last year), then `MIN_ORIGINS` scored ones (`select`): 10
    weeks, or 16 months (a monthly number is also tested at 10 to 12 months, and not at 13 to
    15). With more, it may have another cause, as when a known pattern covers most of its last
    12 periods, so its row says no more than before. All read at the grain the forecast comes in,
    which isn't always the row's: a monthly snapshot at zero every month has no monthly rows, so
    its row is a weekly one, while a method may have been tested on its months."""
    from othor.briefs.outlook import _complete
    from othor.engine.forecast.ets import MIN_POINTS, SEASON
    from othor.engine.forecast.select import MIN_ORIGINS

    g = _own_grain(m, grain)
    own = f"{metric}|{g}"
    if own in (doc.get("selection") or {}):  # a method was tested on it
        return False
    if (doc.get("abstain") or {}).get(own) not in (None, "short_history"):  # another reason kept
        return False
    return len(_complete(points, metric, g)) < max(MIN_POINTS, SEASON.get(g, 0)) + MIN_ORIGINS


def _sources(
    spec: dict[str, Any], metric: str, unread: Sequence[str] = (), *, spoken: bool = False
) -> str:
    """The number's sources, or only `unread`, those it waits for (rules 20, #327): a number
    made from two sources waits for the one that wasn't read, not both. `spoken` (rules 20):
    each in a sentence, as a two-systems card's stored words name it ("the ERP", "the sales
    database", `also.run_names`), never by its key (no database key in plain copy), and said
    once when two read alike ("the spreadsheet"); a source the spec doesn't list keeps its name.
    The row is shown as stored: no page gives it the owner's own name for a source. Before rules
    20 the slot held each name as the spec has it."""
    listed = list(unread) or (spec.get("metrics", {}).get(metric) or {}).get("sources") or []
    names = [str(n) for n in listed]
    if spoken:
        from othor.briefs import also

        said = also.run_names(spec)
        names = list(dict.fromkeys(said.get(n, n) for n in names))
    return " and ".join(names) or "its source"


def _goal_for(doc: dict[str, Any], metric: str, keys: list[str] | None) -> dict[str, Any] | None:
    for g in doc.get("goals_v2") or []:
        if g.get("metric") == metric and (not keys or g.get("key") in keys):
            return dict(g)
    return None


def _chance(spec: dict[str, Any], g: dict[str, Any]) -> str | None:
    p = g.get("probability")
    if p is None:
        return None
    unit = _unit(spec, g["metric"])
    target = values.goal_target(unit, g["target"])
    if g.get("direction", "at_least") == "at_least":
        return (
            f"{p}% likely to reach the {target} goal"
            if p >= 50
            else f"{100 - p}% likely to miss the {target} goal"
        )
    return (
        f"{p}% likely to stay under {target}"
        if p >= 50
        else f"{100 - p}% likely to go over {target}"
    )


def _driver(doc: dict[str, Any], series: str, goal: dict[str, Any] | None = None) -> str | None:
    b = ((doc.get("parts") or {}).get(series) or {}).get("biggest_mover")
    if not b:
        return None
    down = b["part_goes"] == "down"
    p = (goal or {}).get("probability")
    if p is not None and rules.at_least(8):
        # the part that moved most has to explain the outcome said beside it: "likely to miss
        # … mostly higher invoiced value" read as a contradiction (100-night test, 30 Nov 2026)
        below = (float(p) < 50) == (goal.get("direction", "at_least") == "at_least")  # type: ignore[union-attr]
        if down != below:
            return None
    return f"mostly {'lower' if down else 'higher'} {b['name'].lower()}"


def _general(spec: dict[str, Any]) -> set[str]:
    """Known patterns that list no numbers: they touch every row, so they're named once under the
    section, not on each row (owner, 15 Nov 2026)."""
    return {str(p.get("key")) for p in spec.get("suppressions", []) if not p.get("metrics")}


def _known_text(pat: dict[str, Any]) -> str:
    name = str(pat.get("name") or pat["key"])
    return f"includes {name}" if pat.get("effect") else f"{name} (its effect not yet measured)"


def _known(spec: dict[str, Any], doc: dict[str, Any], series: str, periods: list[str]) -> list[str]:
    seen, out, general = set(), [], _general(spec)
    for p in periods:
        for pat in ((doc.get("known_ahead") or {}).get(series) or {}).get(p, []):
            if pat["key"] in seen or str(pat["key"]) in general:
                continue
            seen.add(pat["key"])
            text = _known_text(pat)
            out.append(text if pat.get("effect") else f"known ahead: {text}")
    return out


def note(spec: dict[str, Any], doc: dict[str, Any], shown: list[dict[str, Any]]) -> str | None:
    """The line under the section: the known patterns that list no numbers and touch a shown
    row's forecast, named once."""
    general, seen, names = _general(spec), set(), []
    for r in shown:
        if not r.get("says"):
            continue
        series = f"{r['metric']}|{r['grain']}"
        for pats in ((doc.get("known_ahead") or {}).get(series) or {}).values():
            for pat in pats:
                k = str(pat["key"])
                if k in general and k not in seen:
                    seen.add(k)
                    names.append(_known_text(pat))
    return "Known ahead for the whole business: " + "; ".join(names) + "." if names else None


def _card(
    spec: dict[str, Any],
    unit: str | None,
    label: str,
    mid: Any,
    lo: Any,
    hi: Any,
    target: Any,
    verdict: str | None,
    goal: dict[str, Any] | None,
) -> dict[str, Any]:
    """The forecast as a card (Big Picture, M19.5): the expected value, its likely range and the
    goal, as computed text, and as positions for the range bar (the chart's units)."""

    # the range bar in a scale where the values show (#171: ₹3.6 in crore was 0.0000)
    scale = values.chart_scale(unit, [mid, lo, hi, target])

    def pos(x: Any) -> str:
        return str(Decimal(repr(values.chart_value(unit, x, scale))).quantize(Decimal("0.0001")))

    bad = bool(
        goal
        and goal.get("probability") is not None
        and verdict
        and ("miss" in verdict or "go over" in verdict)
    )
    group = (mid, lo, hi)
    # #333 (figure style 14, 0.53): a value and its range are one group for every unit, as the
    # line says them ('96%' beside '92–99%', never '95.8%'); money only before
    one = values.style_at_least(14) or (values.money_group(*group) is not None and unit == "inr")
    return {
        "label": _cap(label),
        # #316 (figure style 11): the value and its range in one unit, the largest's
        "expected": _one(unit, mid, among=group) if one else _one(unit, mid),
        # a range's ends in one unit (21 Nov 2026): '₹0.81 Cr – ₹1.24 Cr', never '₹80.8 L'
        "low": _one(unit, lo, among=group)
        if one
        else N.show(N.money(lo), like=max(abs(Decimal(str(lo))), abs(Decimal(str(hi)))))
        if unit == "inr"
        else _one(unit, lo),
        "high": _one(unit, hi, among=group) if one else _one(unit, hi),
        "target": values.rounded(unit, target) if target is not None else None,
        "at": {
            "expected": pos(mid),
            "low": pos(lo),
            "high": pos(hi),
            **({"target": pos(target)} if target is not None else {}),
        },
        "verdict": _cap(verdict) if verdict else None,
        "tone": "negative" if bad else "neutral",
    }


def _confidence(t: dict[str, Any] | None) -> dict[str, Any] | None:
    if not t:
        return None
    if t["source"] == "real":
        why = f"inside its range {t['inside']} of the last {t['n']} times"
    else:
        why = f"tested on its last {t['n']} periods: inside its range {t['inside']} times"
    return {"word": WORDS[t["level"]], "level": t["level"], "why": why}


def weak(row: dict[str, Any]) -> str | None:
    """The plain warning a weak forecast's sentence ends with, or None: selected by code from the
    stored confidence level, so an older issue reads the same way."""
    return WEAK.get(str((row.get("confidence") or {}).get("level") or ""))


def about(row: dict[str, Any]) -> list[tuple[str, str]]:
    """What the sentence's (i) holds (0.42): how sure, then how it was made, label and line each.
    Read from the stored row; nothing is worked out here."""
    out: list[tuple[str, str]] = []
    if why := (row.get("confidence") or {}).get("why"):
        out.append(("How sure", _cap(str(why))))
    d = row.get("depth") or {}
    for key, label in (
        ("method", "How it’s made"),
        ("range", "Its range"),
        ("last", "Last time"),
        ("changed", "What changed"),
    ):
        if d.get(key):
            out.append((label, str(d[key])))
    if d.get("parts"):
        out.append(("What drives it", " · ".join(d["parts"])))
    if d.get("technical"):
        out.append(("In detail", str(d["technical"])))
    return out


def _depth(spec: dict[str, Any], doc: dict[str, Any], series: str, metric: str) -> dict[str, Any]:
    """Behind the (i): plain first, the technical term beside it."""
    unit = _unit(spec, metric)
    sel = (doc.get("selection") or {}).get(series) or {}
    out: dict[str, Any] = {}
    if sel:
        how = METHOD_WORDS.get(sel["method"], sel["method"])
        base = METHOD_WORDS.get(sel["baseline"], sel["baseline"])
        mae, bmae = Decimal(str(sel["mae"])), Decimal(str(sel["baseline_mae"]))
        if sel["method"] == sel["baseline"]:
            out["method"] = f"It {how}: nothing tested beat that on this number's own past."
        else:
            better = int(((1 - mae / bmae) * 100).quantize(Decimal(1))) if bmae else 0
            out["method"] = (
                f"It {how}, {better}% more accurate on this number's own past than one that {base}."
            )
        cal = sel.get("calibration") or {}
        k = Decimal(str(cal.get("k") or "1"))
        out["range"] = (
            f"The range is widened {N.number(k):.1}× so most past values would have "
            "fallen inside it."
            if k > 1
            else "The range held most past values without widening."
        )
        out["technical"] = (
            f"{sel['method']} · 80% range (P10–P90) · calibration ×{N.number(k):.1} · "
            f"tested on {sel['periods']} periods"
        )
    last = ((doc.get("track") or {}).get(series) or {}).get("last")
    if last:
        p = dt.date.fromisoformat(last["period"])
        out["last"] = (
            f"{_cap(_period_word(series.split('|')[1], p))}: expected "
            f"{_band(unit, last['p10'], last['p90'], among=(last['actual'],))}, came in at "
            f"{_one(unit, last['actual'], among=(last['p10'], last['p90']))} "
            f"({'inside' if last['inside'] else 'outside'} its range)."
        )
    parts = ((doc.get("parts") or {}).get(series) or {}).get("parts") or []
    if parts:
        out["parts"] = [f"{r['name']}: {_one(unit, r['p50'])} expected" for r in parts]
    ch = (doc.get("changes") or {}).get(series)
    if ch:
        why = {
            "new_actuals": "new actuals came in",
            "known_pattern_changed": "a known pattern changed",
            "goal_changed": "a goal changed",
            "method_changed": "a better method was chosen",
            "definition_changed": "its definition changed",
        }
        out["changed"] = (
            f"Since the last brief: {_one(unit, ch['from'])} → "
            f"{_one(unit, ch['to'])}, because " + ", ".join(why.get(w, w) for w in ch["why"]) + "."
        )
    return out


def _chart(
    spec: dict[str, Any],
    metric: str,
    grain: str,
    rows: list[dict[str, Any]],
    points: list[Point],
    target: str | None,
) -> str | None:
    from othor.briefs.outlook import _complete
    from othor.charts.spec import Annotation, Band, ChartSpec, Period, Series, Unit
    from othor.engine.finding_charts import dump

    unit = _unit(spec, metric)
    actual = _complete(points, metric, grain)[-12:]
    ahead = [r for r in rows if (r.get("v2") or {}).get("p50") is not None]
    if not actual or not ahead:
        return None

    scale = values.chart_scale(
        unit,
        [x for _, x in actual]
        + [r["v2"].get(k) for r in ahead for k in ("p10", "p50", "p90")]
        + [target],
    )

    # metres whole, as the card writes them (0.43.5, figure style 7, the 100-night run of 2 Dec:
    # the chart drew lakh metres with no unit, "Actual · 1.8 L", beside the card's "1,00,034 m")
    lakh = (
        not fmt.said_units()
        and unit == "metres"
        and max(
            [abs(Decimal(repr(x))) for _, x in actual]
            + [abs(Decimal(str(r["v2"].get("p90") or r["v2"]["p50"]))) for r in ahead]
        )
        >= LAKH
    )

    def v(x: Any) -> float:
        if lakh:
            return float(Decimal(str(x)) / LAKH)
        return values.chart_value(unit, x, scale)

    last_p, last_v = actual[-1]
    joint = (last_p.isoformat(), v(Decimal(repr(last_v))))
    fc = [joint, *((r["period"], v(r["v2"]["p50"])) for r in ahead)]
    banded = all(r["v2"].get("p10") is not None for r in ahead)
    band = (
        Band(
            "forecast",
            0.8,
            (joint, *((r["period"], v(r["v2"]["p10"])) for r in ahead)),
            (joint, *((r["period"], v(r["v2"]["p90"])) for r in ahead)),
            role="positive",
        )
        if banded
        else None
    )
    marks = (
        (Annotation("threshold", value=v(target), label=f"goal {values.rounded(unit, target)}"),)
        if target is not None
        else ()
    )
    name = _name(spec, metric)
    end = str(ahead[-1]["period"])
    alt = (
        f"{name}: actuals to {fmt.day_month(last_p)}, then the forecast to "
        f"{fmt.day_month(dt.date.fromisoformat(end))}"
        + (" with its likely range" if banded else "")
        + (f", against the {marks[0].label}." if marks else ".")
    )
    spec_ = ChartSpec(
        id=f"ahead:{metric}:{grain}:{end}",
        kind="line",
        title=f"{name} · what's ahead",
        alt_text=alt,
        unit=Unit("metres", scale="l", decimals=1) if lakh else values.chart_unit(unit, scale),
        period=Period(grain, actual[0][0].isoformat(), end),  # type: ignore[arg-type]
        series=(
            Series(
                "actual",
                "Actual",
                "neutral",
                tuple((p.isoformat(), v(Decimal(repr(x)))) for p, x in actual),
            ),
            Series("forecast", "Forecast", "muted", tuple(fc), style="dotted"),
        ),
        band=band,
        annotations=marks,
        provenance={"metric_id": metric, "source": "forecast v2"},
    )
    return dump(spec_)


def rows(
    spec: dict[str, Any],
    version: dict[str, Any],
    doc: dict[str, Any],
    points: list[Point],
    today: dt.date | None = None,
    stale: Mapping[str, Sequence[str]] | None = None,
) -> list[dict[str, Any]]:
    """One row per headline number (the brief's own, max 6), in the brief's order. `stale`: the
    numbers whose source wasn't read tonight, each with the sources it waits for
    (`step.unread_sources`)."""
    waits = stale or {}
    out = []
    for metric in (version.get("headline") or [])[:6]:
        m = spec.get("metrics", {}).get(metric) or {}
        if m.get("status") not in (None, "active"):
            continue
        name, unit = _name(spec, metric), _unit(spec, metric)
        goal = _goal_for(doc, metric, version.get("goals"))
        if goal is not None and goal.get("why") == "no_monthly_forecast":
            goal = None  # forecast weekly only: show the next forecast, not the far goal
        # a monthly series when the number has a goal or is monthly by nature (owner: next month
        # for a monthly number with no goal); else its weekly series
        has_month = any(r["series"] == f"{metric}|month" for r in doc.get("rows", []))
        grain = "month" if has_month and (goal is not None or m.get("grain") == "month") else "week"
        if not any(r["series"] == f"{metric}|{grain}" for r in doc.get("rows", [])) and has_month:
            grain = "month"
        series = f"{metric}|{grain}"
        mine = _rows_v2(doc, series)
        why = (doc.get("abstain") or {}).get(series)
        if goal is not None and goal.get("probability") is None and goal.get("why"):
            why = why or goal["why"]
        called = goal is not None and goal.get("probability") is not None
        if not why and not called and rules.at_least(11) and repeats_last(doc, series):
            why = "naive"
        # rules 20 (#327): when a source wasn't read tonight, every point of its numbers is stale
        # (`compute._finish`) and the forecast step reads none of them (`SeriesIndex`): no
        # forecast and no reason of its own, so the number read as too little history
        if not why and metric in waits and rules.at_least(20):
            why = "source_stale"
        row: dict[str, Any] = {"metric": metric, "name": name, "grain": grain}
        if why or not mine or not (mine[0].get("v2") or {}).get("p50"):
            row["says"] = None
            said = ABSTAIN if rules.at_least(20) else ABSTAIN_19 if rules.at_least(8) else ABSTAIN_7
            shown = why if why in said else "short_history"  # an unknown reason reads as short
            unread = waits.get(metric, ()) if rules.at_least(20) else ()
            named = _sources(spec, metric, unread, spoken=rules.at_least(20))
            slots = {"sources": named, "periods": _periods(m, grain)}
            row["why"] = said[shown].format(**slots)
            # #327: what it means and what happens next, for the reason really behind the row.
            # With no reason stored, too little history is taken as the reason only for a number
            # the forecast step had on its list, tested no method on, and that has fewer periods
            # than a method is always tested from (`_young`)
            if rules.at_least(20) and shown in WHY_MORE:
                young = not why and _listed(doc, metric) and _young(doc, points, m, metric, grain)
                if why == shown or young:
                    row["why_more"] = _why_more(shown, slots)
            out.append(row)
            continue
        if goal is not None and goal.get("probability") is not None:
            by = dt.date.fromisoformat(str(goal["by"]))
            when = (
                f"for {_fy(by)}" if "to_date" in goal and goal.get("to_date") else f"by {by:%b %Y}"
            )
            group = (goal["projection"], goal["p10"], goal["p90"])
            heading = _one(unit, goal["projection"], like=goal["target"], among=group)
            lead = f"{heading} expected {when}"
            rng = _band(unit, goal["p10"], goal["p90"], among=group)
            bits = [f"{lead} ({rng})", _chance(spec, goal)]
            row["card"] = _card(
                spec,
                unit,
                f"{name} · {when.removeprefix('for ')}",
                goal["projection"],
                goal["p10"],
                goal["p90"],
                goal["target"],
                _chance(spec, goal),
                goal,
            )
            chart_rows = [r for r in mine if r["period"] <= str(goal["by"])]
            target = goal["target"] if not goal.get("to_date") else None
        else:
            first = mine[0]
            p = dt.date.fromisoformat(first["period"])
            v2 = first["v2"]
            bits = [
                f"{_band(unit, v2['p10'], v2['p90'], among=(v2['p50'],))} expected "
                f"{_period_word(grain, p, today)}"
                if v2.get("p10") is not None
                else f"about {_one(unit, v2['p50'])} expected {_period_word(grain, p, today)}"
            ]
            chart_rows = [first]
            target = None
            if v2.get("p10") is not None:
                row["card"] = _card(
                    spec,
                    unit,
                    f"{name} · {_period_word(grain, p, today)}",
                    v2["p50"],
                    v2["p10"],
                    v2["p90"],
                    None,
                    None,
                    None,
                )
        bits.append(_driver(doc, series, goal))
        bits += _known(spec, doc, series, [r["period"] for r in chart_rows])
        row["says"] = " · ".join(b for b in bits if b)
        row["confidence"] = _confidence((doc.get("track") or {}).get(series))
        row["chart"] = _chart(spec, metric, grain, chart_rows, points, target)
        row["depth"] = _depth(spec, doc, series, metric)
        out.append(row)
    return out


def range_chart(c: dict[str, Any]) -> Any:
    """A forecast card's range bar, as a ChartSpec (code, from the computed card): Big Picture's,
    and What's ahead's from 16 Nov 2026 (page, email, PDF)."""
    from othor.charts.spec import Annotation, Category, ChartSpec

    at = c["at"]
    goal = (
        (Annotation("threshold", value=float(at["target"]), label=f"Goal {c['target']}"),)
        if c.get("target") and "target" in at
        else ()
    )
    alt = f"{c['label']}: {c['expected']} expected, most likely {c['low']} to {c['high']}" + (
        f", against the goal of {c['target']}." if goal else "."
    )
    return ChartSpec(
        id=f"range:{c['label']}",
        kind="range_bar",
        title=c["label"],
        alt_text=alt,
        categories=(
            Category("low", float(at["low"]), "positive", label=c["low"]),
            Category("high", float(at["high"]), "positive", label=c["high"]),
            Category("expected", float(at["expected"]), "neutral", label=c["expected"]),
        ),
        annotations=goal,
    )
