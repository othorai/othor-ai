# SPDX-License-Identifier: Apache-2.0
"""Sweep › Smaller changes (0.42, owner 25 Nov 2026): real changes the night found that aren't in
the briefs, so the briefs stay short and nothing real is hidden.

Read from the night's stored results (`detection.json`); nothing is re-tested and nothing here
is a finding, so no brief, Big Picture or money-at-stake line ever reads it. A result is listed
when it cleared the night's bar (raw chance under 1 in 100 and its q at most the spec's `fdr_q`)
and the only thing that stopped it was the money floor ("below materiality"):

- **No money linked:** nothing in rupees rides on the number, so the change can't be sized;
  Othor AI suggests the ₹ number that would size it (`suggest_link`, picked by code from the
  Business Model's names, units and breakdowns), applied with one click as a new version;
- **Under your floor:** its money at risk is under the company's floor;
- **Good news:** it moved the way the owner wants (0.40's good direction).

A goal's landing, a move inside its range and a number set to "just watch" are not changes for
this page. The owner's known patterns, mutes and snoozes apply as they do in Sweep, and one change
is one row (the engine's own de-duplication). A plug-in adds its own rows through
`register_outside` (External Signals' Outside rows). Every figure comes from the stored results
(non-negotiable 1) and the words from the finding templates (`sweep_text`).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from othor.charts.spec import Annotation, ChartSpec, Period, Series, Unit
from othor.core import fmt
from othor.core.numbers import N
from othor.engine import detect, sweep_text, watches
from othor.engine import findings as fnd
from othor.engine.detectors import core
from othor.engine.detectors.base import Context, Result, SeriesIndex

KINDS = ("nomoney", "floor", "good")
CHIPS = (
    ("all", "All"),
    ("nomoney", "No money linked"),
    ("floor", "Under your floor"),
    ("good", "Good news"),
    ("outside", "Outside"),
)
COUNT_LABELS = (
    ("nomoney", "no money linked"),
    ("floor", "under your floor"),
    ("good", "good news"),
    ("outside", "from outside"),
)
# the checks whose money is a share of the number's linked ₹ (`common.at_stake_of_change`): a
# money link sizes their changes from the next night
SIZED_BY_LINK = ("changepoint", "rising_variance")
NOT_A_CHANGE = ("watched:", "inside its range")
SPARK_POINTS = 26
UNIT_TYPE = {
    "inr": "currency",
    "percent": "percent",
    "ratio": "ratio",
    "days": "days",
    "hours": "hours",
    "count": "count",
    "metres": "metres",
}


def _floor(spec: dict[str, Any]) -> Decimal:
    return Decimal(str(spec.get("detectors", {}).get("materiality_inr", "500000")))


def _bar(spec: dict[str, Any]) -> Decimal:
    return Decimal(str(spec.get("detectors", {}).get("fdr_q", "0.01")))


def kind_of(d: dict[str, Any], spec: dict[str, Any]) -> str | None:
    """The row's kind for one stored result, or None when it isn't a smaller change."""
    if d.get("detector") not in core() or d.get("reason") != "below materiality":
        return None
    if not d.get("eligible", True) or d.get("p_value") is None or d.get("q_value") is None:
        return None
    if Decimal(d["p_value"]) >= detect.RAW_P or Decimal(d["q_value"]) > _bar(spec):
        return None
    sl = d.get("slots") or {}
    if sl.get("kind") == "goal":
        return None
    if (d.get("params") or {}).get("at_risk_too_small"):  # #539: linked, but too small to matter
        return None
    said = str((d.get("params") or {}).get("at_risk_direction") or "")
    if said.startswith(NOT_A_CHANGE):
        return None
    if sl.get("good_news") or said.startswith("good:"):
        return "good"
    if d.get("money") is None:
        return "nomoney"
    money = Decimal(str(d["money"]))
    return "floor" if 0 < money < _floor(spec) else None


def _as_result(d: dict[str, Any]) -> Result:
    w = d["window"]
    return Result(
        detector=d["detector"],
        version=str(d.get("version") or ""),
        series=list(d.get("series") or []),
        metric=d["metric"],
        breakdown=d.get("breakdown") or "",
        breakdown_value=d.get("breakdown_value"),
        window=(dt.date.fromisoformat(w[0]), dt.date.fromisoformat(w[1])),
        statistic=d.get("statistic"),
        p_value=d.get("p_value"),
        effect=d.get("effect"),
        strong=bool(d.get("strong")),
        direction=d.get("direction") or "none",
        money=d.get("money"),
        money_basis=d.get("money_basis") or "",
        entities=list(d.get("entities") or []),
        slots=dict(d.get("slots") or {}),
        evidence=list(d.get("evidence") or []),
        state_hint=d.get("state_hint") or "assessed",
        reasons=list(d.get("reasons") or []),
        reconstructed_only=bool(d.get("reconstructed_only")),
        params=dict(d.get("params") or {}),
        eligible=True,
        reason=d.get("reason"),
        q_value=d.get("q_value"),
        family=d.get("family") or "",
    )


def _held(
    r: Result, mutes: list[dict[str, Any]], snoozes: list[dict[str, Any]], today: dt.date
) -> bool:
    fp = fnd.fingerprint(r)
    if any(
        s["fingerprint"] == fp and today <= dt.date.fromisoformat(str(s["until"])[:10])
        for s in snoozes
    ):
        return True
    pat = fnd.pattern(r)
    return any(m.get("pattern") == pat for m in mutes)


def _order_index(spec: dict[str, Any], metric: str) -> int:
    order = list(spec.get("order") or [])
    return order.index(metric) if metric in order else len(order)


def finding_of(r: Result, spec: dict[str, Any], day: dt.date) -> dict[str, Any]:
    """The result as a finding body (as `findings.build` writes one), with its words: what Watch,
    Mute and the words read. Its status is "smaller": it was never a finding."""
    st, conf = detect.state(r)
    f: dict[str, Any] = {
        "fingerprint": fnd.fingerprint(r),
        "status": "smaller",
        "detector": r.detector,
        "version": r.version,
        "family": r.family,
        "metric": r.metric,
        "breakdown": r.breakdown,
        "breakdown_value": r.breakdown_value,
        "series": r.series,
        "entities": sorted(r.entities),
        "direction": r.direction,
        "state": st,
        "confidence": conf,
        "money": r.money,
        "money_basis": r.money_basis,
        "p_value": r.p_value,
        "q_value": r.q_value,
        "window": [r.window[0].isoformat(), r.window[1].isoformat()],
        "reconstructed_only": r.reconstructed_only,
        "slots": r.slots,
        "params": r.params,
        "evidence": r.evidence[:50],
        "reasons": r.reasons,
        "first_seen": {"date": day.isoformat()},
        "days_open": 0,
        "change": "",
    }
    try:
        f["text"] = sweep_text.words(f, spec)
    except (KeyError, TypeError, ValueError, ArithmeticError):  # a slot its words don't expect
        f["text"] = {
            "label": sweep_text.name_of(r.detector),
            "money": "",
            **sweep_text._generic(f, spec),
        }
    return f


def select(
    results: list[dict[str, Any]],
    spec: dict[str, Any],
    *,
    today: dt.date,
    mutes: list[dict[str, Any]] | tuple[()] = (),
    snoozes: list[dict[str, Any]] | tuple[()] = (),
    held: bool = False,
) -> list[dict[str, Any]]:
    """The smaller changes among one run's stored results, in the page's order: no money linked,
    under your floor (largest first), good news; within a kind, the Business Model's order.
    Each: {"kind", "finding", "money", "held"}. `held`: keep the ones the owner muted or
    snoozed too, marked (the page lists them apart, each with Undo)."""
    ctx = Context(spec, "", today, SeriesIndex([]), {})
    picked: list[tuple[Result, str, bool]] = []
    for d in results:
        k = kind_of(d, spec)
        if k is None:
            continue
        r = _as_result(d)
        if detect.suppressed_by(ctx, r):
            continue
        on_hold = _held(r, list(mutes), list(snoozes), today)
        if on_hold and not held:
            continue
        r.passed = True  # only so the engine's de-duplication reads it as one of tonight's
        picked.append((r, k, on_hold))
    detect._dedupe(ctx, [r for r, _, _ in picked])
    out = [
        {"kind": k, "finding": finding_of(r, spec, today), "money": r.money, "held": h}
        for r, k, h in picked
        if r.passed
    ]
    out.sort(
        key=lambda p: (
            KINDS.index(p["kind"]),
            -Decimal(str(p["money"] or 0)),
            _order_index(spec, p["finding"]["metric"]),
            p["finding"]["fingerprint"],
        )
    )
    return out


# --- Othor AI's money link (a draft until the owner applies it) --------------------------------


def _usable(m: dict[str, Any]) -> bool:
    from othor import figures

    return m.get("status", "active") == "active" and figures.is_listed(m)


def suggest_link(spec: dict[str, Any], metric: str, breakdown: str) -> str | None:
    """The ₹ number that would size a change in `metric` (its `at_stake`), picked by code: the
    number's own ₹ part, else a ₹ number of its family, else the headline ₹ number (then any ₹
    number) that has the change's breakdown. None for a ₹ number, one already linked, or when
    nothing fits. A ₹ flow only: a balance summed over weeks would mean nothing."""
    metrics = spec.get("metrics", {})
    m = metrics.get(metric)
    if not m or m.get("unit", "inr") == "inr" or m.get("at_stake"):
        return None

    def fits(k: str) -> bool:
        t = metrics.get(k) or {}
        return (
            k != metric
            and t.get("unit", "inr") == "inr"
            and t.get("kind", "flow") == "flow"
            and t.get("status", "active") == "active"
            and (not breakdown or breakdown in (t.get("breakdowns") or []))
        )

    for c in m.get("components") or []:
        if fits(str(c)):
            return str(c)
    ranked = sorted(metrics, key=lambda k: (_order_index(spec, k), k))
    fam = m.get("family")
    if fam:
        same = [k for k in ranked if metrics[k].get("family") == fam and fits(k)]
        if same:
            return same[0]
    heads = [k for k in ranked if metrics[k].get("headline") and fits(k)]
    rest = [k for k in ranked if _usable(metrics[k]) and fits(k)]
    return (heads or rest or [None])[0]


def name_of(spec: dict[str, Any], key: str) -> str:
    return str(spec.get("metrics", {}).get(key, {}).get("name") or key.replace("_", " "))


# --- the small chart ----------------------------------------------------------------------------


def _parse_series(sid: str) -> tuple[str, str, str, str | None] | None:
    parts = sid.split("|")
    if len(parts) != 4:
        return None
    return parts[0], parts[1], parts[2], parts[3] or None


def spark(
    f: dict[str, Any], series: SeriesIndex, spec: dict[str, Any], role: str
) -> ChartSpec | None:
    """The row's small line: the last 26 points of the series the check tested, the week the
    change began marked. A `ChartSpec`, drawn by `render_svg`."""
    key = _parse_series((f.get("series") or [""])[0])
    if key is None:
        return None
    s = series.get(*key)
    if s is None:
        return None
    pts = [(p.isoformat(), float(v)) for p, v in zip(s.periods, s.values, strict=True) if v == v]
    pts = pts[-SPARK_POINTS:]
    if len(pts) < 3:
        return None
    sl = f.get("slots") or {}
    at = str(sl.get("change_week") or sl.get("started") or f["window"][0])[:10]
    marks = (Annotation(type="vline", at=at, role="muted"),) if pts[0][0] < at <= pts[-1][0] else ()
    name = name_of(spec, s.metric) + (f", {s.breakdown_value}" if s.breakdown_value else "")
    unit = str(spec.get("metrics", {}).get(s.metric, {}).get("unit") or "count")
    last = dt.date.fromisoformat(pts[-1][0])
    return ChartSpec(
        id=f"smaller:{f['fingerprint']}",
        kind="sparkline",
        title=name,
        alt_text=f"{name}, the last {len(pts)} {s.grain}s to {fmt.day_month(last)}",
        unit=Unit(type=UNIT_TYPE.get(unit, "count")),  # type: ignore[arg-type]
        period=Period(s.grain, pts[0][0], pts[-1][0]),  # type: ignore[arg-type]
        series=(Series("value", name, role, tuple(pts), style="smooth"),),  # type: ignore[arg-type]
        annotations=marks,
    )


def role_of(kind: str, f: dict[str, Any]) -> str:
    """Good news in the theme's blue; a move against the number's good way, or money at risk,
    in red; otherwise ink."""
    if kind == "good":
        return "positive"
    said = str((f.get("params") or {}).get("at_risk_direction") or "")
    return "negative" if kind == "floor" or said.startswith("bad:") else "neutral"


# --- the rows -----------------------------------------------------------------------------------

# a plug-in's own rows (External Signals' Outside): fn(rv, s, spec) -> [row]; each row as `_row`
# returns it, with "outside": True and its own "kinds"
OutsideFn = Callable[[Any, Any, dict[str, Any]], list[dict[str, Any]]]
_OUTSIDE: list[OutsideFn] = []


def register_outside(fn: OutsideFn) -> None:
    if fn not in _OUTSIDE:
        _OUTSIDE.append(fn)


def floor_text(spec: dict[str, Any]) -> str:
    return sweep_text.money(_floor(spec))


def tag(kind: str, spec: dict[str, Any], money: Any = None) -> dict[str, str]:
    if kind == "floor":
        return {
            "kind": "floor",
            "text": f"{sweep_text.money(money)} at risk · under your {floor_text(spec)} floor",
        }
    if kind == "good":
        return {"kind": "good", "text": "Good news"}
    return {"kind": "none", "text": "No money linked"}


def provenance(f: dict[str, Any], spec: dict[str, Any], run_line: str) -> str:
    """What the row's (i) holds (rule 5): the check, what it tested, its chance, its money and the
    run; the technical words live here, not on the row."""
    label = sweep_text.name_of(f["detector"])
    start, end = (dt.date.fromisoformat(x) for x in f["window"])
    q = Decimal(str(f["q_value"]))
    p = Decimal(str(f["p_value"]))
    money = (
        f"money at risk {sweep_text.money(f['money'])} ({f['money_basis']}), under the floor of "
        f"{floor_text(spec)}"
        if f.get("money") is not None
        else "no money at risk: "
        + (
            "it moved the way you want"
            if f["status"] == "smaller" and _good(f)
            else "nothing in rupees is linked to this number"
        )
    )
    return (
        f"{label} on {name_of(spec, f['metric'])}"
        + (f" ({f['breakdown_value']})" if f.get("breakdown_value") else "")
        + f", {fmt.day_month(start)} to {fmt.day_month(end)} · p = {N.number(p):.4}, "
        f"q = {N.number(q):.4} against the night's bar of {N.number(_bar(spec)):.2}"
        f" · {money} · {run_line}"
    )


def _good(f: dict[str, Any]) -> bool:
    said = str((f.get("params") or {}).get("at_risk_direction") or "")
    return bool((f.get("slots") or {}).get("good_news")) or said.startswith("good:")


def _row(
    p: dict[str, Any], spec: dict[str, Any], series: SeriesIndex | None, run_line: str
) -> dict[str, Any]:
    f, kind = p["finding"], p["kind"]
    w = f.get("text") or {}
    link = None
    hint = None
    if kind == "nomoney" and f["detector"] in SIZED_BY_LINK:
        to = suggest_link(spec, f["metric"], f.get("breakdown") or "")
        if to:
            link = {"metric": f["metric"], "to": to}
            hint = f"Link it to {name_of(spec, to)} so the change can be sized?"
    where = f"{name_of(spec, f['metric'])}" + (
        f" · {f['breakdown']} {f['breakdown_value']}" if f.get("breakdown_value") else ""
    )
    return {
        "fp": f["fingerprint"],
        "kinds": [kind],
        "outside": False,
        "tags": [tag(kind, spec, f.get("money"))],
        "title": w.get("title", ""),
        "line": w.get("line", ""),
        "sub": where,
        "hint": hint,
        "link": link,
        "chart": spark(f, series, spec, role_of(kind, f)) if series is not None else None,
        "watch": watches.can_draft(f),
        "prov": provenance(f, spec, run_line),
    }


def rows(
    rv: Any, s: Any, today: dt.date, series: SeriesIndex | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(rows, on hold): every row for one run, the night's own smaller changes then each
    plug-in's; and the ones the owner muted or snoozed here, each with its title for Undo."""
    from othor.engine import holds

    spec = rv.compiled
    snoozes, mutes = holds.active(s, today)
    picked = select(rv.results, spec, today=today, mutes=mutes, snoozes=snoozes, held=True)
    line = (
        f"run #{rv.run.number:04d} of {fmt.day_month(rv.run.run_date)}, Business Model version "
        f"{rv.spec.ontology_version}"
    )
    out = [_row(p, spec, series, line) for p in picked if not p["held"]]
    for fn in _OUTSIDE:
        out += fn(rv, s, spec)
    on_hold = [
        {"fp": p["finding"]["fingerprint"], "title": (p["finding"].get("text") or {}).get("title")}
        for p in picked
        if p["held"]
    ]
    return out, on_hold


def has_outside() -> bool:
    return bool(_OUTSIDE)


def offered_links(rv: Any, s: Any, today: dt.date, metric: str) -> set[str]:
    """The ₹ numbers this page suggests for `metric` tonight (what Link to money accepts): its own
    rows' and each plug-in's."""
    out: set[str] = set()
    for fn in _OUTSIDE:
        for r in fn(rv, s, rv.compiled):
            if (r.get("link") or {}).get("metric") == metric:
                out.add(r["link"]["to"])
    for p in select(rv.results, rv.compiled, today=today, held=True):
        f = p["finding"]
        if p["kind"] == "nomoney" and f["metric"] == metric and f["detector"] in SIZED_BY_LINK:
            to = suggest_link(rv.compiled, metric, f.get("breakdown") or "")
            if to:
                out.add(to)
    return out


def counts(all_rows: list[dict[str, Any]]) -> dict[str, int]:
    c = {k: sum(1 for r in all_rows if k in r["kinds"]) for k in KINDS}
    c["outside"] = sum(1 for r in all_rows if r["outside"])
    c["all"] = len(all_rows)
    return c


def shown(all_rows: list[dict[str, Any]], show: str) -> list[dict[str, Any]]:
    if show == "outside":
        return [r for r in all_rows if r["outside"]]
    if show in KINDS:
        return [r for r in all_rows if show in r["kinds"]]
    return all_rows


def find(rv: Any, s: Any, today: dt.date, fp: str) -> dict[str, Any] | None:
    """A smaller change's finding body by its fingerprint, held or not (Watch, Mute and Undo read
    it as a finding)."""
    del s
    for p in select(rv.results, rv.compiled, today=today, held=True):
        if p["finding"]["fingerprint"] == fp:
            return dict(p["finding"])
    return None
