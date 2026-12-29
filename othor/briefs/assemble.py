# SPDX-License-Identifier: Apache-2.0
"""One brief issue from one run (docs/04 §8–9, M8). Pure: the same run outputs and brief version
give the same bytes, so the run's `brief` step, replay and the previews (New brief 4c1, Edit
brief's "Today with this change") all call this one function.

The issue: the question line, the title and line (templates, each clause only when true), the
headline tiles, up to 4 ranked items with their charts, the Watching line, Ask today, the full
detail (Situation, Since yesterday) and the counts against Sweep ("N more in Sweep"). No model:
a rewrite of the prose happens after the run, outside it, behind the numbers guard.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from othor import figures
from othor.briefs import (
    actions,
    ahead,
    consequence,
    ordinary,
    rank,
    rules,
    scope,
    tiles,
    title,
    values,
)
from othor.core import fmt
from othor.core.numbers import N
from othor.engine.store import Point
from othor.engine.sweep_text import money, money_tag

FORMAT = 1
HEADLINE_MAX = 6
NO_GOAL_QUESTION = "What changed in the business since yesterday, and where do I need to step in?"


# --- the default brief (decided 5 Nov 2026): created at the first run, no model ---------------


def default_version(spec: dict[str, Any]) -> dict[str, Any]:
    goals = sorted(spec.get("forecast", {}).get("goals", []), key=lambda g: (g["by"], g["key"]))
    metrics = spec.get("metrics", {})
    year = next((g for g in goals if g.get("aggregate") == "fiscal_year_total"), None)
    top = year or (goals[0] if goals else None)
    if top is None:
        question = NO_GOAL_QUESTION
    elif (
        top.get("aggregate") == "fiscal_year_total"
        and metrics.get(top["metric"], {}).get("unit") == "inr"
    ):
        question = (
            f"Are we on track for {money(top['target'])} this year, and where do I need to step in?"
        )
    else:
        question = f"Are we on track for {top['name']}, and where do I need to step in?"
    active = [k for k, m in metrics.items() if m.get("status") == "active"]
    headline: list[str] = []
    for g in ([year] if year else []) + [g for g in goals if g is not year]:
        if g["metric"] in active and g["metric"] not in headline:
            headline.append(g["metric"])
    for k in sorted(active):
        if metrics[k].get("headline") and k not in headline:
            headline.append(k)
    return {
        "name": "Leadership",
        "question": question,
        "scope": {"metrics": None, "exclude": {}},
        "headline": headline[:HEADLINE_MAX],
        "ask_owner": "top_item",
        "goals": [g["key"] for g in goals],
        "schedule": "daily",
        "time": "06:00",
        "email_format": "simple",
    }


# --- the issue ---------------------------------------------------------------------------------


def with_pinned(
    ranked: list[dict[str, Any]],
    found: list[dict[str, Any]],
    spec: dict[str, Any],
    run_date: dt.date,
    pinned: list[str],
) -> list[dict[str, Any]]:
    """A finding the owner added to this brief (10o) is always one of its items while it is open
    and in scope, in its ranked place; the lowest of the rest makes room ("item 4 moves to more
    in Sweep")."""
    from othor.engine.findings import pattern_of

    if not pinned:
        return ranked
    want = set(pinned)
    full = rank.rank(found, spec, run_date, n=len(found))
    pins = [f for f in full if pattern_of(f) in want]
    if not pins or all(f in ranked for f in pins):
        return ranked
    room = rank.ITEMS - len(pins)
    others = [f for f in full if f not in pins][: max(room, 0)]
    keep = {id(f) for f in pins + others}
    return [f for f in full if id(f) in keep][: rank.ITEMS]


def _names(spec: dict[str, Any]) -> dict[str, str]:
    return {k: str(m.get("name") or k) for k, m in spec.get("metrics", {}).items()}


def _item(
    f: dict[str, Any], n: int, spec: dict[str, Any], run_date: dt.date, stale: set[str]
) -> dict[str, Any]:
    w = f.get("text") or {}
    c = consequence.of(f, spec, run_date)
    sl = f.get("slots") or {}
    # 0.40: a move its good direction reads as good news, or a number to just watch (no money)
    reads = "good_news" if sl.get("good_news") else "watch" if sl.get("watch") else None
    return {
        **({"reads": reads} if reads else {}),
        "rank": n,
        "fingerprint": f["fingerprint"],
        "detector": f["detector"],
        "metric": f["metric"],
        "label": w.get("label", f["detector"]),
        "state": f["state"],
        "confidence": f.get("confidence"),
        "change": f.get("change", ""),
        "money": money_tag(f),
        "title": w.get("title", ""),
        "line": w.get("line", ""),
        "consequence": c,
        "chart": f.get("chart"),
        "rows": _rows(w.get("rows")) if not f.get("chart") else None,
        "link": "reasons" if f["state"] == "not_determinable" else "calc",
        "stale": f["metric"] in stale,
        "score": str(rank.score(f, spec, run_date).quantize(Decimal("0.01"))),
    }


def _also(f: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    """A finding riding with an item (rules 16): the number it is on, its title and money, and
    its fingerprint, so the item opens it (its own provenance)."""
    return {
        "fingerprint": f["fingerprint"],
        "metric": names.get(f["metric"], f["metric"]),
        "title": (f.get("text") or {}).get("title", ""),
        "money": money_tag(f),
    }


def breach_chart(
    f: dict[str, Any], spec: dict[str, Any], record: list[dict[str, Any]], points: list[Point]
) -> str | None:
    """A forecast breach item's chart (brief rules 4, 0.41): the periods up to the one outside
    its range, each with the range stated before it (the run's forecasts of record), stored in
    the issue as canonical JSON. None when the run can't draw it (the item keeps its rows)."""
    from othor.engine import sweep_charts
    from othor.engine.finding_charts import dump

    sl = f.get("slots") or {}
    rows = sweep_charts.breach_rows_from_record(record, points, f["metric"], sl.get("grain") or "")
    chart = sweep_charts.forecast_breach(f, rows, spec, card=True)
    if chart is None and rules.at_least(9):
        # rules 9 (0.43.3, indigodemo's Leadership brief of 1 Dec): fewer than three periods
        # with a forecast of record drew nothing; the period's own range, expected and actual
        chart = sweep_charts.breach_range(f, spec)
    return dump(chart) if chart else None


def _rows(r: dict[str, Any] | None, n: int = 3) -> dict[str, Any] | None:
    """A card with no chart by design (missing records) shows its top rows instead (4d)."""
    if not r or not r.get("rows"):
        return None
    keep = (
        [0, 1, len(r["headers"]) - 1] if len(r["headers"]) > 3 else list(range(len(r["headers"])))
    )
    return {
        **r,
        "headers": [r["headers"][i] for i in keep],
        "rows": [[row[i] for i in keep] for row in r["rows"][:n]],
        "more": max(len(r["rows"]) - n, 0),
    }


def _breach(w: dict[str, Any]) -> Decimal:
    """How far past its threshold a breached watch is, as a share: the Watching line names the
    largest breach first (M10b; it followed watch ids before)."""
    try:
        v, t = Decimal(str(w.get("value"))), Decimal(str(w.get("threshold")))
    except (ArithmeticError, ValueError):
        return Decimal(0)
    return abs(v - t) / abs(t) if t else abs(v - t)


def _watching(
    spec: dict[str, Any], sc: dict[str, Any], watches: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    out = []
    for w in sorted(watches, key=lambda x: (-_breach(x), str(x.get("id")))):
        if w.get("status") != "breached" or not scope.watch_in(spec, sc, w):
            continue
        kind = (w.get("indicator") or {}).get("kind")
        unit = values.watch_unit(spec, w.get("indicator"))
        value = values.watch_text(w["value"], kind, unit) if w.get("value") is not None else "—"
        thr = values.watch_text(w["threshold"], kind, unit)
        out.append(
            {
                "id": w["id"],
                "label": w["label"],
                "text": (
                    f"{w['label']} · {value} · alert {w['direction']} {thr}"
                    + (f" · owner {w['owner_name']}" if w.get("owner_name") else "")
                ),
            }
        )
    return out


WIDE = values.word("goal.wide")  # #197 (0.42.3): heading for the target, its range crosses it


def wide_range(g: dict[str, Any]) -> bool:
    """A goal with a range and no likelihood whose forecast meets the target while the range
    crosses it: amber like At risk, but On course, wide range (#197, owner 29 Nov 2026: an
    insurer's 'at most 3.5 days' heading for 3.1 d with a 1.0–5.1 d range read as a mistake)."""
    if g.get("probability") is not None or g.get("projection") is None:
        return False
    if g.get("lower") is None or g.get("upper") is None:
        return False
    lo, hi, t, p = (Decimal(str(g[k])) for k in ("lower", "upper", "target", "projection"))
    meets = p >= t if g.get("direction", "at_least") == "at_least" else p <= t
    return meets and lo <= t <= hi


def goal_lines(
    spec: dict[str, Any],
    keys: list[str],
    goals: list[dict[str, Any]],
    sc: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The goals a brief watches (decided 6 Nov 2026): "Net revenue FY27 · at today’s pace ₹57.2
    Cr against the ₹60 Cr goal (80% band ₹55.9–58.5 Cr)" (figure style 9; before, "Net revenue
    FY27 · ₹60 Cr target · tracking ₹57.2 Cr"). Tone: `off` (red) when the whole band misses
    the target, `risk` (amber) when the target is inside the band, `ok` otherwise."""
    metrics = spec.get("metrics", {})
    out = []
    for g in goals:
        if g["key"] not in keys or (sc is not None and not scope.goal_in(spec, sc, g)):
            continue
        m = metrics.get(g["metric"], {})
        unit = m.get("unit")
        name = str(m.get("name") or g["metric"])
        by = dt.date.fromisoformat(str(g["by"]))
        target = values.goal_target(unit, g["target"])
        tracking = values.rounded(unit, g["projection"], like=g["target"])
        if g.get("period") in ("month", "quarter"):  # 0.43 (#206): tested on this one
            head = f"{name} · {target} target this {g['period']}"
        elif g.get("aggregate") == "fiscal_year_total":
            head = f"{name} FY{by.year % 100:02d} · {target} target"
        else:
            head = f"{name} · {target} target by {fmt.day_month(by)}"
        # rules 11 (0.47.2): a goal the forecast can't call keeps the forecast of record's
        # projection, the current trend carried on; said so, as the action plan says it
        pace = rules.at_least(11) and g.get("probability") is None
        text = f"{head} · {'at today’s pace' if pace else 'tracking'} {tracking}"
        if values.style_at_least(9):  # the one goal wording (0.48, owner 4 Dec 2026)
            if g.get("period") in ("month", "quarter"):
                head = f"{name} this {g['period']}"
            elif g.get("aggregate") == "fiscal_year_total":
                head = f"{name} FY{by.year % 100:02d}"
            else:
                head = f"{name} by {fmt.day_month(by)}"
            text = f"{head} · {values.goal_words(unit, g['projection'], g['target'])}"
        tone = "ok"
        if g.get("lower") is not None and g.get("upper") is not None:
            # figure style 11 (0.50): "(likely range ₹54.1–59.2 Cr)", never "(80% band …)"
            rng = values.band(unit, g["lower"], g["upper"], like=g["target"])
            text += f" ({values.likely_range(rng)})"
            lo, hi, t = (Decimal(str(g[k])) for k in ("lower", "upper", "target"))
            miss = hi < t if g.get("direction", "at_least") == "at_least" else lo > t
            tone = "off" if miss else ("risk" if lo <= t <= hi else "ok")
        elif not g.get("on_track"):
            tone = "off"
        if g.get("probability") is not None:  # one forecast, one rule (21 Nov 2026)
            from othor.engine.forecast.goals_v2 import OFF_TRACK, ON_TRACK

            p = int(g["probability"])
            text += f" · {p}% likely"
            tone = "ok" if p >= ON_TRACK else ("off" if p <= OFF_TRACK else "risk")
        line = {"key": g["key"], "text": text, "tone": tone, "on_track": bool(g.get("on_track"))}
        if tone == "risk" and rules.at_least(7) and wide_range(g):
            line["wide"] = True  # only when so: stored issues and goldens keep their shape
        out.append(line)
    return out


class _Spec:
    """The one thing `detect.pattern_applies` reads from a run's context: a metric's record."""

    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec

    def metric(self, key: str) -> dict[str, Any]:
        return dict(self.spec.get("metrics", {}).get(key) or {})


def _known(
    spec: dict[str, Any], metric: str, run_date: dt.date
) -> list[tuple[dt.date, dt.date, str, list[str]]]:
    """Confirmed known patterns that cover this metric's total (the same rule as Sweep: an
    entity's pause never explains a total), with their settle-by, to name them on a tile."""
    from othor.engine.detect import pattern_applies, windows

    out: list[tuple[dt.date, dt.date, str, list[str]]] = []
    for p in spec.get("suppressions", []):
        if p.get("confirmed", True) is False:
            continue
        if not pattern_applies(_Spec(spec), p, metric, None, []):  # type: ignore[arg-type]
            continue
        settle = dt.timedelta(days=int(p.get("settle_days") or 0))
        label = str(p.get("short") or p.get("name") or p.get("key"))
        for a, b in windows(p, range(run_date.year - 1, run_date.year + 1)):
            out.append((a, b + settle, label, []))
    return out


def _good(f: dict[str, Any]) -> bool:
    return bool((f.get("slots") or {}).get("good_news"))


def _since(found: list[dict[str, Any]], run_date: dt.date) -> dict[str, int]:
    open_ = [f for f in found if f["status"] == "open"]
    good = 0
    if rules.at_least(6):  # good news apart, never new or open (rules 6, fixes 0.42.1)
        good = sum(1 for f in open_ if _good(f))
        open_ = [f for f in open_ if not _good(f)]
    out = _since_counts(open_, found, run_date)
    if good:  # only then, so an issue without good news keeps its bytes
        out["good news"] = good
    return out


def more_tags(findings: list[dict[str, Any]], shown: set[str]) -> dict[str, int]:
    """Rules 14 (owner, 7 Dec 2026): of the open findings Sweep has and the brief doesn't show,
    how many got worse tonight and how many are good news, for "5 more in Sweep · 1 worse ·
    1 good news". "Since yesterday" still counts only what the brief shows (rules 13)."""
    left = [f for f in findings if f.get("status") == "open" and f["fingerprint"] not in shown]
    good = [f for f in left if _good(f)]
    return {
        "worse": sum(1 for f in left if f.get("change") == "Worse" and not _good(f)),
        "good news": len(good),
    }


def _on_page(
    found: list[dict[str, Any]], items: list[dict[str, Any]], still_open: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Rules 13 (#317 c): "Since yesterday" counts the open findings the issue shows (its items
    and its "Still open" line) and every finding closed tonight in its scope; before, every open
    finding in its scope, so "1 new" could sit over a page with no New item."""
    if not rules.at_least(13):
        return found
    on = {str(i["fingerprint"]) for i in items} | {str(r["fingerprint"]) for r in still_open}
    on |= {str(a["fingerprint"]) for i in items for a in i.get("also") or []}  # rules 16
    return [f for f in found if f["status"] != "open" or str(f["fingerprint"]) in on]


def _since_counts(
    open_: list[dict[str, Any]], found: list[dict[str, Any]], run_date: dt.date
) -> dict[str, int]:
    return {
        "new": sum(1 for f in open_ if f.get("change") == "New"),
        "worse": sum(1 for f in open_ if f.get("change") == "Worse"),
        "better": sum(1 for f in open_ if f.get("change") == "Better"),
        # a finding that came back within the week is open again (findings.CAME_BACK)
        "open": sum(1 for f in open_ if str(f.get("change", "")).startswith(("Open", "Came back"))),
        "resolved": sum(
            1
            for f in found
            if f["status"] == "resolved"
            and (f.get("resolved") or {}).get("date") == run_date.isoformat()
        ),
    }


def _period_tag(f: dict[str, Any], was: dict[str, Any] | None) -> str:
    """A Weekly or Monthly issue's change tag (M15.7c part B): against the brief's previous
    issue, not last night. The same 10% rule as the nightly tags (`findings._tag`)."""
    from othor.engine.findings import MOVED

    if was is None:
        return "New"
    a, b = Decimal(was.get("money") or 0), Decimal(f.get("money") or 0)
    if a and b > a * (1 + MOVED):
        return "Worse"
    if a and b < a * (1 - MOVED):
        return "Better"
    return f"Open · day {N.count(int(f.get('days_open') or 1))}"


def _since_period(
    mine: Callable[[dict[str, Any]], bool], found: list[dict[str, Any]], was: dict[str, Any]
) -> dict[str, int]:
    """What changed in the period: tonight's open findings by their period tag, and those open
    at the previous issue (in this brief's scope) that are open no longer."""
    open_ = [f for f in found if f["status"] == "open"]
    now = {f["fingerprint"] for f in open_}
    tags = [str(f.get("change", "")) for f in open_]
    return {
        "new": tags.count("New"),
        "worse": tags.count("Worse"),
        "better": tags.count("Better"),
        "open": sum(1 for t in tags if t.startswith("Open")),
        "resolved": sum(1 for fp, w in sorted(was.items()) if fp not in now and mine(w)),
    }


FIRST_METRICS = 4
FIRST_METRICS_NOTE = "No headline numbers chosen yet; showing your first confirmed numbers."


def tile_metrics(spec: dict[str, Any], version: dict[str, Any], points: list[Point]) -> list[str]:
    """The numbers a brief's tiles show: its chosen headline numbers, or, when none are chosen,
    the first confirmed numbers in its scope that have data (as `_first_metrics` picks them).
    The forecast step forecasts these (v0.19 fix, 15 Nov 2026), so What's ahead has a forecast
    for every tile. Pure; from the run's sealed context, so replay agrees."""
    chosen = list(version.get("headline") or [])
    if chosen:
        return chosen
    metrics = spec.get("metrics", {})
    sc = version.get("scope") or {}
    have = {p.metric for p in points if p.value is not None}
    out: list[str] = []
    for key in spec.get("order") or sorted(metrics):
        m = metrics.get(key) or {}
        if m.get("status") != "active" or not figures.is_listed(m):
            continue
        if not scope.tile_in(spec, sc, key) or key not in have:
            continue
        out.append(key)
        if len(out) == FIRST_METRICS:
            break
    return out


def _first_metrics(
    spec: dict[str, Any],
    sc: dict[str, Any],
    points: list[Point],
    record: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    run_date: dt.date,
    stale_as_of: dict[str, dt.date] | None,
) -> list[dict[str, Any]]:
    """A brief with no headline numbers shows the first confirmed metrics that have a value, in
    the Ontology's order, as the first-run screen (2o) does (owner, 7 Nov 2026; v0.11)."""
    metrics = spec.get("metrics", {})
    out: list[dict[str, Any]] = []
    for key in spec.get("order") or sorted(metrics):
        m = metrics.get(key) or {}
        if m.get("status") != "active" or not figures.is_listed(m):
            continue
        if not scope.tile_in(spec, sc, key):
            continue
        t = tiles.tile(
            spec,
            key,
            points,
            record,
            goals,
            run_date,
            stale_as_of=stale_as_of,
            known=_known(spec, key, run_date),
        )
        if t:
            out.append(t)
        if len(out) == FIRST_METRICS:
            break
    return out


SETTLED_DAYS = 7


def _changed_on(
    found: list[dict[str, Any]], previous: list[dict[str, Any]], run_date: dt.date
) -> dict[str, dt.date]:
    """Each open finding's day of its last change in this brief: tonight when it's new, worse,
    better or back; else the day yesterday's brief kept (or, for an issue from before 0.28.4,
    the day Sweep first saw it)."""
    prev = {p["fingerprint"]: p for p in previous}
    out: dict[str, dt.date] = {}
    for f in found:
        if f.get("status") != "open":
            continue
        fp = f["fingerprint"]
        moved = not str(f.get("change") or "").startswith("Open")
        p = prev.get(fp) or {}
        if moved:
            out[fp] = run_date
        elif p.get("since"):
            out[fp] = dt.date.fromisoformat(str(p["since"]))
        else:
            out[fp] = dt.date.fromisoformat(
                str((f.get("first_seen") or {}).get("date") or run_date.isoformat())
            )
    return out


def situation_text(
    first: str, head: str, ranked: list[dict[str, Any]], items: list[dict[str, Any]]
) -> str:
    """The sentences under the title: a known pause the title had no room for, then the top
    item's headline unless the title is it, then each other item's own title (0.28.4: what it's
    about, not its detail lines). The title is already above, so nothing in it is said again
    (4d1, M12b), and the top item is said once: in its headline or by its title, never both (the
    100-night test, 24 Nov 2026)."""
    top = title.headline(ranked) if ranked else ""
    said = head
    titled: str | None = None
    if rules.at_least(2):
        # #164 (rules 2): the title with its "Still open, day N: " taken off, and the finding
        # whose headline it is, whose own title would tell it again in other words (1 Nov:
        # "South fell ₹1.4 Cr; West’s rise hid it." under the South fall's title)
        said = title.STILL_OPEN.sub("", head)
        titled = next(
            (str(f.get("fingerprint")) for f in ranked if title.headline([f]) == said), None
        )
    lead = top if top and top != said else ""
    if rules.at_least(3) and first and "known pause" in lead:
        first = ""  # the lead's own words name the pause: say it once (rules 3, 0.40)
    top_fp = ranked[0].get("fingerprint") if lead else None
    rest = [
        str(i["title"]).rstrip(".") + "."
        for i in items
        if i.get("title")
        and str(i["title"]) not in head
        and (top_fp is None or i.get("fingerprint") != top_fp)
        and (titled is None or i.get("fingerprint") != titled)
    ]
    out = " ".join(x for x in [first, lead, *rest] if x)
    return once(out) if rules.at_least(6) else out


def once(text: str) -> str:
    """Each sentence once (rules 6, fixes 0.42.1): two items with the same words never make the
    Situation say a sentence twice."""
    seen: set[str] = set()
    kept: list[str] = []
    for s in re.split(r"(?<=[.!?])\s+", text.strip()):
        if s and s not in seen:
            seen.add(s)
            kept.append(s)
    return " ".join(kept)


def assemble(
    spec: dict[str, Any],
    version: dict[str, Any],
    *,
    run_date: dt.date,
    findings: list[dict[str, Any]],
    watches: list[dict[str, Any]],
    goals: list[dict[str, Any]],
    record: list[dict[str, Any]],
    points: list[Point],
    sweep_counts: dict[str, int],
    tests: int,
    stale_as_of: dict[str, dt.date] | None = None,
    unread_sources: dict[str, list[str]] | None = None,
    forecast: dict[str, Any] | None = None,
) -> dict[str, Any]:
    sc = version.get("scope") or {}
    names = _names(spec)
    stale = set(stale_as_of or {})
    # a brief with picked numbers shows items on its own numbers (Option A, owner 20 Nov 2026)
    # (a finding the owner added to it stays one of its items, 10o)
    from othor.engine.findings import pattern_of

    mine = scope.in_brief(spec, version)
    added = set(version.get("pinned") or [])
    found = [
        f
        for f in findings
        if mine(f) or (added and pattern_of(f) in added and scope.finding_in(spec, sc, f))
    ]
    for f in found:
        f.setdefault("stale", f["metric"] in stale)
    period = version.get("period")
    if period:  # Weekly or Monthly: tagged against the brief's previous issue (M15.7c)
        was = period.get("open") or {}
        for f in found:
            if f["status"] == "open":
                f["change"] = _period_tag(f, was.get(f["fingerprint"]))
    # 0.28.4 (owner, 19 Nov 2026; the 100-night test): an item unchanged for a week leaves the top
    # items for the "Still open" line; it comes back the night it changes (worse, better, back)
    since = _changed_on(found, version.get("previous") or [], run_date)
    pinned = set(version.get("pinned") or [])
    # a daily brief only: a Weekly or Monthly one sees an item once a period
    if rules.at_least(12):  # 0.50.1 (#322): a finding added to the brief never settles
        kept = {f["fingerprint"] for f in found if pinned and pattern_of(f) in pinned}
    else:  # rules 1–11 compared a fingerprint with the pinned patterns: it settled (replay)
        kept = pinned
    settled = {
        fp
        for fp, d in since.items()
        if not period and (run_date - d).days >= SETTLED_DAYS and fp not in kept
    }
    live = [f for f in found if f["fingerprint"] not in settled]
    # rules 16 (owner, 14 Dec 2026): one story on two numbers takes one place; the other rides
    # with the item (`also`), never folded away when the owner added it to the brief
    held = {f["fingerprint"] for f in live if pinned and pattern_of(f) in pinned}
    live, also = rank.twins(live, spec, run_date, keep=held)
    ranked = rank.rank(live, spec, run_date, previous=version.get("previous") or [])
    picked = {str(m) for m in version.get("headline") or []}
    if scope.focus(spec, version) is not None and picked:
        # owner, 20 Nov 2026: a focused brief's own numbers lead; findings on their parts (net
        # revenue under DSO) only fill the places left, each group in its ranked order
        full = rank.rank(live, spec, run_date, n=len(live), previous=version.get("previous") or [])
        own = [f for f in full if f.get("metric") in picked]
        ranked = (own + [f for f in full if f.get("metric") not in picked])[: rank.ITEMS]
    ranked = with_pinned(ranked, live, spec, run_date, version.get("pinned") or [])
    lead_fp: str | None = None
    if rules.at_least(13) and ranked:
        # 0.51 (#315, #308): one lead rule, and the lead is item 1, so the headline, the first
        # item's tag, Ask today and every page that shows the brief's lead name one item
        from othor.night_facts import choose_lead

        top, _changed = choose_lead(ranked)
        if top is not None:
            ranked = [top, *(f for f in ranked if f is not top)]
            lead_fp = str(top["fingerprint"])
    items = [
        {**_item(f, i + 1, spec, run_date, stale), "since": since[f["fingerprint"]].isoformat()}
        for i, f in enumerate(ranked)
    ]
    by_fp = {f["fingerprint"]: f for f in found}
    for it in items:
        if also.get(it["fingerprint"]):
            it["also"] = [_also(by_fp[fp], names) for fp in also[it["fingerprint"]]]
    if rules.at_least(4):  # 0.41: a forecast breach item carries its own chart
        for it, f in zip(items, ranked, strict=True):
            if f["detector"] == "forecast_breach" and not it.get("chart"):
                it["chart"] = breach_chart(f, spec, record, points)
    still_open = [
        {
            "fingerprint": f["fingerprint"],
            "title": (f.get("text") or {}).get("title", ""),
            # rules 13 (#317 e): its nights open, as the headline's "for N days" counts them
            "days": int(f.get("days_open") or 1)
            if rules.at_least(13)
            else (run_date - since[f["fingerprint"]]).days,
        }
        for f in sorted(
            (
                f
                for f in found
                if f["fingerprint"] in settled
                # rules 17 (#398): good news isn't still open, as in the "Still open" list
                and (figures.is_open_problem(f) if rules.at_least(17) else rank.eligible(f))
            ),
            key=lambda f: (-Decimal(str(f.get("money") or 0)), f["fingerprint"]),
        )
    ]
    ts = [
        t
        for m in version.get("headline") or []
        if (
            t := tiles.tile(
                spec,
                m,
                points,
                record,
                goals,
                run_date,
                stale_as_of=stale_as_of,
                known=_known(spec, m, run_date),
            )
        )
    ]
    shown_tiles = ts or _first_metrics(spec, sc, points, record, goals, run_date, stale_as_of)
    quiet = not items
    ask = None
    pic: dict[str, Any] = {"lines": []}
    if quiet:
        head = title.quiet_title(ts, names)
        if still_open:  # owner, 21 Nov 2026: say what is still open, the largest first
            days = {f["fingerprint"]: int(f.get("days_open") or 1) for f in found}
            head = title.still_open_title(
                [{"title": r["title"], "day": days.get(r["fingerprint"], 1)} for r in still_open]
            )
        floor = money(spec.get("detectors", {}).get("materiality_inr", "500000"))
        on_plan = bool(ts) and all(t["comparison"]["text"].startswith(title.ON_PLAN) for t in ts)
        lead = ""
        if on_plan and rules.at_least(10):
            lead = title.steady_lead(ts)
        elif on_plan:
            lead = (
                "The headline number is on plan. "
                if len(ts) == 1
                else f"All {N.count(len(ts))} headline numbers are on plan. "
            )
        sub = lead + (
            f"{N.count(tests)} tests found nothing above the {floor} floor in this brief’s scope."
        )
        # Morning Brief 2.4 (owner, 20 Nov 2026): the ordinary picture of the brief's own numbers,
        # picked and computed by code from the run's points; updates, never findings
        watched = set(version.get("goals") or [])
        pic = ordinary.picture(
            spec,
            [str(t["metric"]) for t in shown_tiles if t.get("metric")],
            points,
            record=record,
            goals=[g for g in goals if g.get("key") in watched],
            stale=stale,
        )
    else:
        head = title.lead_headline(ranked)
        # brief rules 19: what moved first, then what held, never the headline's own number
        sub = title.line(ts, names, lead=title.lead_metric(ranked))
        if version.get("ask_owner", "top_item") == "top_item":
            ask = title.ask_today(ranked, spec.get("owners") or [], spec)
        else:
            got = title.ask_today(ranked, spec.get("owners") or [], spec)
            ask = {**got, "to": version["ask_owner"], "role": ""} if got else None
    shown = {i["fingerprint"] for i in items} | {
        a["fingerprint"] for i in items for a in i.get("also") or []
    }
    in_sweep = sweep_counts.get("findings", 0)
    drill = ((ranked[0].get("slots") or {}).get("drill") or {}) if ranked else {}
    pause = title.pause_sentence(drill)
    # a known pause the title had no room for goes first (decided 6 Nov 2026)
    first = pause if pause and title.paused_note(drill) not in head else ""
    situation = situation_text(first, head, ranked, items)
    gls = goal_lines(spec, version.get("goals") or [], goals, sc)
    # What to do (Morning Brief 2.5, #110): the next steps, picked by code from the items, goals
    # and watches above; stored only when there are some, so every other issue keeps its bytes
    todo = actions.build(
        spec,
        sc,
        items=items,
        findings={f["fingerprint"]: f for f in found},
        goals=[g for g in goals if g.get("key") in (version.get("goals") or [])],
        goal_lines=gls,
        watches=watches,
        ask=ask,
        # 0.33.1: a quiet night's largest still-open finding; only the brief's own watches
        still_open=still_open,
        watch_ok=lambda w: scope.watch_in_brief(spec, version, w),
    )
    # What's ahead follows the tiles the brief shows: its chosen headline numbers, or the first
    # confirmed numbers when none are chosen (v0.19 fix, 15 Nov 2026)
    on_tiles = {**version, "headline": [x["metric"] for x in shown_tiles if x.get("metric")]}
    # a stale number waits for the sources that weren't read tonight (`step.unread_sources`)
    waits = {m: (unread_sources or {}).get(m, []) for m in sorted(stale)}
    ahead_rows = ahead.rows(spec, on_tiles, forecast or {}, points, today=run_date, stale=waits)
    issue = {
        "format": FORMAT,
        "brief": {"name": version.get("name", ""), "version": version.get("number", 1)},
        "date": run_date.isoformat(),
        "question": version.get("question", ""),
        "time": version.get("time", "06:00"),
        "quiet": quiet,
        "title": head,
        "line": sub,
        "tiles": shown_tiles,
        "items": items,
        "more_in_sweep": max(in_sweep - len(shown & {f["fingerprint"] for f in findings}), 0),
        "since": _since_period(mine, found, period.get("open") or {})
        if period
        else _since(_on_page(found, items, still_open), run_date),
        "watching": _watching(spec, sc, watches),
        "ask": ask,
        "still_open": still_open,
        "situation": situation,
        "goals": gls,
        # v0.19 (M19.4): where each headline number is heading, in plain words
        "ahead": ahead_rows,
        "ahead_note": ahead.note(spec, forecast or {}, ahead_rows),
        "stale": sorted(stale),
        "checks": {
            "title": [] if quiet else title.check_title(head, ranked),
            "ask": title.check_ask(ask) if ask else [],
        },
        "tests": tests,
        "prose": {"source": "template"},
    }
    if todo:
        issue["actions"] = todo
    if lead_fp is not None:  # rules 13: the item that leads (only then: older issues keep bytes)
        issue["lead"] = lead_fp
    if rules.at_least(14):  # only then, so an issue made before keeps its bytes
        issue["more"] = more_tags(findings, shown)
    if quiet and pic["lines"]:  # only then, so every other issue keeps its bytes
        issue["ordinary"] = {"intro": ordinary.INTRO, "lines": pic["lines"]}
    if period:  # only then, so a daily issue keeps its bytes
        issue["period"] = {"from": period["from"], "word": period["word"]}
    if shown_tiles and not ts:
        # no headline numbers chosen: the first confirmed metrics with a value (v0.11); only then,
        # so every other issue keeps its bytes
        issue["tiles_note"] = FIRST_METRICS_NOTE
    return issue
