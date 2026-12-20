# SPDX-License-Identifier: Apache-2.0
"""One figure, one place (0.48 F2, owner 4 Dec 2026): every count shown on more than one page is
defined here, once, and every page, panel, email and tool reads it from here.

Why: pages that counted the same thing their own way disagreed (Home's "10 of the 11 checks"
beside Sweep's "10 / 12"; the brief's since line against its own boxes), and a fix on one page
never reached the others. `tests/guards/test_one_count.py` fails when a module outside this one
counts these things by the known patterns again; `tests/web/test_same_counts.py` renders every
page on the sample company and checks they show the same numbers.

Each function takes an optional `scope`: a brief's scope (`othor.briefs.scope`, None: the whole
company), so a per-person view later passes its own and every figure narrows the same way.

What the engine sealed in a run (outputs.json, Run.summary, BriefIssue.body) is read, never
recounted here: a run's tests are the detection's count (`detect.Detection.counts`), its findings
those it sealed with the owner's holds applied now (`findings.overlay`, `findings.view_counts`).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable, Iterable, Mapping
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.numbers import N

Scope = Mapping[str, Any] | None

# --- tests run ------------------------------------------------------------------------------


def tests_run(doc: Mapping[str, Any] | None) -> int:
    """The night's tests: the detection's count, as the run sealed it (`detect.Detection.counts`
    "tests": every eligible result with a p-value in a reporting pool). `doc` is anything that
    carries it: the run's sweep document (outputs.json "sweep"), `Run.summary["sweep"]`, the
    detect step's detail, a brief issue's body."""
    return int((doc or {}).get("tests") or 0)


def tests_of_run(settings: Any, run: Any) -> int:
    """`tests_run` for a run, read from its stored outputs (0 before it detected)."""
    if run is None:
        return 0
    from othor.engine.store import RunFiles, read_json

    out = read_json(RunFiles(settings.runs_dir(run.company_id), run.id).outputs_json) or {}
    return tests_run(out.get("sweep"))


def tests_weighed(params: Mapping[str, Any] | None) -> int | None:
    """The tests a finding's false-discovery correction weighed it with: its own group's tests,
    goal checks and other groups' (outside numbers) left out (`detect.bh`). Shown against
    `tests_run`, never instead of it. None when the finding carries none."""
    n = (params or {}).get("tests")
    return int(n) if n is not None else None


# --- findings -------------------------------------------------------------------------------


def _finding_ok(spec: Mapping[str, Any] | None, scope: Scope, f: Mapping[str, Any]) -> bool:
    if scope is None or spec is None:
        return True
    from othor.briefs.scope import finding_in

    return finding_in(dict(spec), dict(scope), dict(f))


def _watch_ok(spec: Mapping[str, Any] | None, scope: Scope, w: Mapping[str, Any]) -> bool:
    if scope is None:
        return True
    if spec is None:  # a scope with nothing to check it against: fail closed
        return False
    from othor.briefs.scope import watch_in

    return watch_in(dict(spec), dict(scope), dict(w))


def finding_counts(
    shown: list[dict[str, Any]],
    watches: list[dict[str, Any]],
    sealed: Mapping[str, Any],
    *,
    spec: Mapping[str, Any] | None = None,
    scope: Scope = None,
) -> dict[str, int]:
    """Open · new · needs confirmation · watching · suppressed · resolved: the run's findings
    with the owner's holds applied now (`shown`, from `findings.overlay`), the watches the run
    evaluated still active now, and the run's sealed counts (`sealed`: its known patterns). The
    one count Sweep's tabs, Home, the brief list, System Health and the tools read."""
    from othor.engine import findings as fnd

    mine = [f for f in shown if _finding_ok(spec, scope, f)]
    ws = [w for w in watches if _watch_ok(spec, scope, w)]
    return fnd.view_counts(mine, ws, dict(sealed))


def open_findings(
    shown: Iterable[dict[str, Any]],
    *,
    spec: Mapping[str, Any] | None = None,
    scope: Scope = None,
) -> list[dict[str, Any]]:
    """The findings open now (holds applied), in the order given."""
    return [f for f in shown if f.get("status") == "open" and _finding_ok(spec, scope, f)]


def found_by_check(
    shown: Iterable[dict[str, Any]], also: Iterable[Mapping[str, Any]] = ()
) -> dict[str, dict[str, int]]:
    """Each check's findings open now and what it also found with no money (Sweep's "Also found"),
    by check: {detector: {"findings": n, "also": n}} (0.61.0: the Detectors table's Today column,
    and the strip's card)."""
    out: dict[str, dict[str, int]] = {}
    for f in open_findings(shown):
        out.setdefault(str(f["detector"]), {"findings": 0, "also": 0})["findings"] += 1
    for a in also:
        out.setdefault(str(a["detector"]), {"findings": 0, "also": 0})["also"] += 1
    return out


def findings_now(s: Session, stored: list[dict[str, Any]], today: dt.date) -> list[dict[str, Any]]:
    """A run's stored findings as the pages show them today: with the snoozes and mutes active
    now (`findings.overlay`)."""
    from othor.engine import findings as fnd
    from othor.engine import holds

    snoozes, mutes = holds.active(s, today)
    return fnd.overlay(stored, snoozes, mutes, today)


# the since line's words, in its order (8b1)
SINCE_WORDS: tuple[str, ...] = ("new", "worse", "better", "open", "resolved", "good news")


def is_good_news(item: Mapping[str, Any]) -> bool:
    """A brief item its number's good direction reads as good news (0.40)."""
    return item.get("reads") == "good_news"


def is_open_problem(f: Mapping[str, Any]) -> bool:
    """A finding counted as still open, in every place that counts or lists what is open (the
    brief's "N still open" line and list, its quiet headline): open, not a question waiting for
    the owner's confirmation, and not good news (rules 3, 0.40; the quiet headline from rules
    17, #398)."""
    return (
        f.get("status") == "open"
        and f.get("state") != "needs_confirmation"
        and not (f.get("slots") or {}).get("good_news")
    )


def _bucket(change: str) -> str | None:
    if change in ("New", "Worse", "Better"):
        return change.lower()
    if change.startswith(("Open", "Came back")):
        return "open"
    return None


def since(body: Mapping[str, Any]) -> dict[str, int]:
    """A brief issue's "since" counts: new · worse · better · open · resolved (· good news), as
    the issue stored them (`assemble._since`, or the period's for a Weekly or Monthly issue). The
    boxes, the about line, the PDF and the email all read this, so an issue says one thing. An
    issue stored before good news stood apart (rules 6) counted its good-news items with the
    others: they are taken out here and shown as good news (fixes 0.42.1), the stored body kept."""
    got = {str(k): int(v or 0) for k, v in (body.get("since") or {}).items()}
    if "good news" in got:
        return got
    good = [i for i in body.get("items") or [] if is_good_news(i)]
    if not good:
        return got
    for i in good:
        b = _bucket(str(i.get("change") or ""))
        if b is not None and got.get(b):
            got[b] -= 1
    got["good news"] = len(good)
    return got


def since_line(body: Mapping[str, Any]) -> str:
    """'2 new · 1 worse · 1 open · 1 good news': `since` in words, zeros left out."""
    got = since(body)

    return " · ".join(f"{N.count(got[w])} {w}" for w in SINCE_WORDS if got.get(w))


def more_line(n: int, tags: Mapping[str, Any] | None) -> str:
    """'5 more in Sweep · 1 worse · 1 good news' (owner, 7 Dec 2026; brief rules 14): the open
    findings the brief leaves out, naming those that got worse or are good news, zeros left
    out; '5 more in Sweep' when neither. Empty when none is left out."""
    if n <= 0:
        return ""
    parts = [f"{N.count(n)} more in Sweep"]
    for w in ("worse", "good news"):
        k = min(int((tags or {}).get(w) or 0), n)
        if k:
            parts.append(f"{N.count(k)} {w}")
    return " · ".join(parts)


# --- checks ---------------------------------------------------------------------------------


def checks(
    coverage: Iterable[Mapping[str, Any]],
    *,
    scope: Scope = None,
    also: Callable[[Mapping[str, Any]], bool] | None = None,
) -> dict[str, int]:
    """How many checks ran, out of how many: the Sweep strip's squares (M15.2, 0.47.2). Every
    shipped core check with a trace in the run's coverage, a plug-in's check on a night it ran,
    and the outside-numbers check where External Signals is on (grey until it runs). Only
    checks that are switched on count (owner, 4 Dec 2026): without External Signals, "10 of 11"
    everywhere, and every check ran is 100%. Ran: ran or partly. Home's Intelligence, System
    Health, Sweep and the chat read it.
    `not_on`: the outside check counted while it waits for a link (switched on, not yet run):
    every other check ran when `ran + not_on == total`.
    `also`: a check that didn't run counted as able to (what applying answers would buy)."""
    del scope  # every check runs for the whole company; the argument keeps the one signature
    from othor.engine import sweep_text

    cov = {str(c["detector"]): c for c in coverage}
    core = checks_on()
    names = [n for n in cov if n in core] + sorted(n for n in cov if n not in core)
    ran = sum(
        1
        for n in names
        if cov[n].get("status") in ("ran", "partly") or (also is not None and also(cov[n]))
    )
    # the outside check counts only where External Signals is on (owner, 4 Dec 2026: "count only
    # checks that are switched on"): there it waits, grey, for a link until it runs
    not_on = 0 if sweep_text.OUTSIDE in cov or not outside_on() else 1
    total = len(names) + not_on
    return {"total": total, "ran": ran, "could_not_run": total - ran, "not_on": not_on}


def checks_on() -> set[str]:
    """The core checks the product runs tonight (Forecast breach from M7, 5 Nov 2026); a plug-in's
    checks show in their own places. Sweep's `shipped` lists them in the boards' order."""
    from othor.core import features
    from othor.engine.detectors import core

    return {
        d.name
        for d in core().values()
        if d.enabled or (d.name == "forecast_breach" and features.FORECASTS)
    }


def outside_on() -> bool:
    """Whether the outside-numbers check is switched on here (External Signals installed)."""
    from othor.engine import sweep_text

    return sweep_text.has_words(sweep_text.OUTSIDE)


def share(ran: int, total: int) -> int | None:
    """Intelligence: the share of the checks that ran, a whole percent (None: no checks)."""
    return round(100 * ran / total) if total else None


# --- metrics --------------------------------------------------------------------------------


def _metric_ok(spec: Mapping[str, Any], scope: Scope, key: str) -> bool:
    if scope is None:
        return True
    from othor.briefs.scope import metric_in

    return metric_in(dict(spec), dict(scope), key)


def _keys(spec: Mapping[str, Any]) -> list[str]:
    metrics = spec.get("metrics") or {}
    order = [k for k in spec.get("order") or [] if k in metrics]
    seen = set(order)
    return order + [k for k in metrics if k not in seen]


def is_listed(m: Mapping[str, Any]) -> bool:
    """A number the owner sees: helper numbers (parts of a formula) are never listed."""
    return m.get("listed") is not False


def metrics_listed(spec: Mapping[str, Any], *, scope: Scope = None) -> list[str]:
    """The numbers the Business Model lists, in its order, those waiting for a source included."""
    metrics = spec.get("metrics") or {}
    return [k for k in _keys(spec) if is_listed(metrics[k]) and _metric_ok(spec, scope, k)]


def metrics_active(spec: Mapping[str, Any], *, scope: Scope = None) -> list[str]:
    """The listed numbers computed every night (status active): what Sweep, System Health and the
    brief count as "numbers"."""
    metrics = spec.get("metrics") or {}
    return [
        k
        for k in metrics_listed(spec, scope=scope)
        if metrics[k].get("status", "active") == "active"
    ]


def metrics_waiting(spec: Mapping[str, Any], *, scope: Scope = None) -> list[str]:
    """The listed numbers waiting for a source (status needs_source)."""
    metrics = spec.get("metrics") or {}
    return [
        k for k in metrics_listed(spec, scope=scope) if metrics[k].get("status") == "needs_source"
    ]


def numbers_covered(spec: Mapping[str, Any], scope: Scope) -> tuple[int, int]:
    """(numbers a person covers, the numbers they could): the Business Model's active numbers
    with an area, and those in the person's part (`scope.metric_in`, their single numbers
    included). People's "N of M numbers" on the draft card, the coverage page and the will-see
    line read it (Members 2.0/3.0)."""
    from othor.briefs.scope import metric_in

    metrics = spec.get("metrics") or {}
    listed = [
        k
        for k, m in sorted(metrics.items())
        if (m or {}).get("status") in (None, "active") and (m or {}).get("area")
    ]
    if scope is None:
        return len(listed), len(listed)
    areas = scope.get("areas")
    adds = scope.get("adds") or []
    if not areas and not adds:
        return 0, len(listed)
    return sum(1 for k in listed if metric_in(dict(spec), dict(scope), k)), len(listed)


# --- a member's Sweep (Members 3.0, 0.50) -----------------------------------------------------


def _result_ok(spec: Mapping[str, Any], scope: Scope, r: Mapping[str, Any]) -> bool:
    if scope is None:
        return True
    from othor.briefs.scope import in_view

    return in_view(dict(scope), "finding", dict(r), dict(spec))


def tests_in_view(
    doc: Mapping[str, Any] | None,
    results: Iterable[Mapping[str, Any]] = (),
    *,
    spec: Mapping[str, Any] | None = None,
    scope: Scope = None,
) -> int:
    """The night's tests a viewer's part holds: the whole company's sealed count
    (`tests_run`) for an admin; for a member, the tests of the night (each eligible result with
    a p-value) on their numbers and places. Sweep's "Tests today" reads it for both."""
    if scope is None:
        return tests_run(doc)
    from othor.engine.sweep_funnel import is_test

    # 0.61.0: a test as the sealed count has it (a pool that reports), so a member's Detailed
    # Sweep report adds up as an admin's does
    return sum(1 for r in results if is_test(r) and _result_ok(spec or {}, scope, r))


# a check's unit → what one of it is in its results (a series, a breakdown, a pair, a name)
_SERIES_UNITS = ("series", "metrics", "numbers", "forecasts")
_ENTITY_UNITS = ("entities", "customers")


def _subjects(r: Mapping[str, Any], unit: str) -> set[Any]:
    if unit in _ENTITY_UNITS:
        names = [str(x) for x in r.get("entities") or []]
        if r.get("breakdown_value") is not None:
            names.append(str(r["breakdown_value"]))
        return set(names)
    if unit in _SERIES_UNITS:
        return {(r.get("metric"), r.get("breakdown") or "", r.get("breakdown_value"))}
    if unit == "breakdowns":
        return {(r.get("metric"), r.get("breakdown") or "")}
    return {(r.get("metric"), tuple(r.get("series") or ()), r.get("family"))}


def check_coverage(
    c: Mapping[str, Any],
    results: Iterable[Mapping[str, Any]] = (),
    *,
    spec: Mapping[str, Any] | None = None,
    scope: Scope = None,
    places: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
) -> tuple[int, int]:
    """(checked, could check) of one check's coverage for a viewer: the run's sealed counts for
    an admin; for a member, what the check tested in their part, in its own unit (series,
    breakdowns, pairs, customers). A customer (a name, not a place) is theirs when the night's
    stored list of names puts it in one of their places (`places`: breakdown → name → its
    other breakdowns' values, from the entity check's inputs); otherwise it is left out, as a
    finding about it is. The Sweep table's Coverage column reads it."""
    if scope is None:
        return int(c.get("checked") or 0), int(c.get("eligible_total") or 0)
    from othor.briefs.scope import only_of

    unit = str(c.get("unit") or "")
    name = c.get("detector")
    mine = [r for r in results if r.get("detector") == name]
    seen: set[Any] = set()
    if unit in _ENTITY_UNITS:
        only = only_of(scope)
        for r in mine:
            if not _area_of_metric_ok(spec or {}, scope, r.get("metric")):
                continue
            attrs = (places or {}).get(str(r.get("breakdown") or ""), {})
            for n in _subjects(r, unit):
                vals = attrs.get(n) or {}
                if (
                    only
                    and all(str(vals.get(b)) in vs for b, vs in only.items() if b in vals)
                    and any(b in vals for b in only)
                ) or not only:
                    seen.add(n)
        return len(seen), len(seen)
    for r in mine:
        if _result_ok(spec or {}, scope, r):
            seen |= _subjects(r, unit)
    return len(seen), len(seen)


def _area_of_metric_ok(spec: Mapping[str, Any], scope: Scope, metric: Any) -> bool:
    """A customer check's number is one of theirs, or a helper number with no area of its own
    (invoiced value, behind net revenue): the customer's place then decides."""
    from othor.briefs.scope import metric_in

    if metric is None or not ((spec.get("metrics") or {}).get(metric) or {}).get("area"):
        return True
    return metric_in(dict(spec), dict(scope or {}), metric)


# --- to review ------------------------------------------------------------------------------


def to_review(s: Session, *, scope: Scope = None) -> int:
    """What waits in To review: the open proposals (a join's tabs aside; two goal proposals that
    say the same thing count once), the good directions still open on a number that has none,
    and Othor AI's decisions to check. The Business Model's To review tab, Home and the redirect
    after a decision read it."""
    del scope  # proposals are the company's; the argument keeps the one signature
    from othor.engine.models import Proposal
    from othor.ontology import service

    rows = s.scalars(
        sa.select(Proposal).where(Proposal.status == "open", Proposal.kind != "join")
    ).all()
    metrics: dict[str, dict[str, Any]] | None = None
    heads: set[str] = set()
    n = 0
    for p in rows:
        if p.kind == DIRECTION_KIND:
            if metrics is None:
                metrics = {r.key: dict(r.body or {}) for r in service.active(s, ["metric"])}
            m = metrics.get(str((p.evidence or {}).get("metric") or ""))
            if m is None or m.get("good_when"):
                continue  # gone, or set on the number since
            n += 1
            continue
        key = twin_key(p)
        if key in heads:
            continue
        heads.add(key)
        n += 1
    return n + len(decided(s))


DIRECTION_KIND = "direction"  # a good-direction proposal (0.40, `home.directions_ai`)
DECIDED_BY = "othor_ai"  # a record Othor AI decided (v0.12, `home.answers`)


def decided(s: Session) -> list[Any]:
    """Live records Othor AI decided that the owner hasn't confirmed yet."""
    from othor.ontology.models import OntologyRecord

    # M15.1: filtered in the database (SQLite and PostgreSQL alike), not over every live record
    q = (
        sa.select(OntologyRecord)
        .where(
            OntologyRecord.status == "active",
            OntologyRecord.source_ref["decided_by"].as_string() == DECIDED_BY,
        )
        .order_by(OntologyRecord.type, OntologyRecord.key)
    )
    return list(s.scalars(q))


def twin_key(p: Any) -> str:
    """Proposals that say the same thing: a goal's head (number, year, target), else itself (23
    Nov 2026, indigodemo: two goals on the same number, year and target)."""
    if p.kind == "goal":
        text = str(p.text)
        if " → " in text:  # before 0.48: "Net revenue FY27 target ₹60 Cr → tracking ₹57.2 Cr"
            return "goal:" + text.split(" → ", 1)[0]
        # 0.48, the one goal wording: "Net revenue FY27 · at today’s pace ₹57.2 Cr against the
        # ₹60 Cr goal": the head and the target, never the projection
        head, _, rest = text.partition(" · at today’s pace ")
        return "goal:" + head + " · " + rest.rpartition(" against the ")[2]
    return str(p.id)


# --- watching -------------------------------------------------------------------------------


def watching(
    s: Session, doc: Mapping[str, Any], *, scope: Scope = None, spec: Any = None
) -> list[dict[str, Any]]:
    """The watches the run evaluated (its sweep document), still active now (a stopped one leaves
    at once), each with its row."""
    from othor.engine.models import Watch

    active = {str(w.id): w for w in s.scalars(sa.select(Watch).where(Watch.stopped_at.is_(None)))}
    if scope is None:  # Members 2.0 (0.49): a member's request counts their watches only
        from othor.core import viewing

        scope = viewing.scope()
        if scope is not None and spec is None:
            spec = latest_spec(s)
    out = []
    for w in doc.get("watches", []):
        row = active.get(w["id"])
        if row is None or not _watch_ok(spec, scope, {**w, "indicator": row.indicator or {}}):
            continue
        out.append({**w, "row": row})
    return out


def latest_spec(s: Session) -> dict[str, Any]:
    from othor.ontology.models import Spec

    row = s.scalars(
        sa.select(Spec).order_by(Spec.ontology_version.desc(), Spec.created_at.desc()).limit(1)
    ).first()
    return dict(row.compiled) if row is not None else {}


def watching_since(w: Mapping[str, Any], run_date: dt.date) -> dt.date:
    """Watching since: the watch's own start, never later than the night that evaluated it nor
    than the day its alert line was first crossed (0.47.2)."""
    days = [dt.date.fromisoformat(str(w["since"])), run_date]
    if w.get("status") == "breached" and w.get("breached_since"):
        days.append(dt.date.fromisoformat(str(w["breached_since"])))
    return min(days)


def breached_since(w: Mapping[str, Any], run_date: dt.date) -> dt.date | None:
    """The day a breached watch first crossed its alert line, as the run evaluated it (never a
    later night's: an old brief keeps its own date); None when it isn't breached."""
    if w.get("status") != "breached" or not w.get("breached_since"):
        return None
    return min(dt.date.fromisoformat(str(w["breached_since"])), run_date)


# --- briefs, recipients, sources ------------------------------------------------------------


def briefs(s: Session, *, scope: Scope = None) -> list[Any]:
    """The company's active briefs, in their order."""
    del scope
    from othor.briefs import service

    return service.active(s)


def recipients(s: Session, brief_id: Any) -> int:
    """A brief's active recipients."""
    from othor.briefs.models import Recipient

    return int(
        s.scalar(
            sa.select(sa.func.count())
            .select_from(Recipient)
            .where(Recipient.brief_id == brief_id, Recipient.status == "active")
        )
        or 0
    )


def sources_in_use(spec: Mapping[str, Any], *, scope: Scope = None) -> int:
    """The sources the Business Model reads (its compiled spec's)."""
    del scope
    return len(spec.get("sources") or {})


def sources_connected(s: Session) -> list[Any]:
    """The company's sources still connected (or paused): the Data sources page's list."""
    from othor.connectors.models import Source

    return list(
        s.scalars(
            sa.select(Source).where(
                Source.deleted_at.is_(None), Source.status.in_(("connected", "paused"))
            )
        )
    )


# --- weeks ----------------------------------------------------------------------------------


def week_of(d: dt.date) -> dt.date:
    """The Monday that starts the calendar week (Mon–Sun) `d` falls in: one week everywhere
    (the engine's weekly periods, the outlook, What's ahead, the Digest)."""
    from othor.engine.periods import period_start

    return period_start(d, "week")


def this_week(run_date: dt.date) -> tuple[dt.date, dt.date]:
    """(Monday, Sunday) of the week the run date falls in: the brief's and the outlook's "this
    week" (rules 11)."""
    start = week_of(run_date)
    return start, start + dt.timedelta(days=6)


def is_this_week(monday: dt.date, today: dt.date) -> bool:
    """Whether the week starting `monday` is the week `today` falls in."""
    return monday <= today < monday + dt.timedelta(weeks=1)


# --- goals (0.48 F3/F4) -----------------------------------------------------------------------


def goals_shown(s: Session, settings: Any = None) -> dict[str, dict[str, Any]]:
    """Each goal as tonight's pages show it (the latest night's `goals_shown`, the forecast the
    brief, Home, the Business Model and the Forecasts page read, #170), by its key: its
    projection, range and chance. Empty without a sealed night or its files."""
    from othor.core import plugins
    from othor.engine.forecast.goals_v2 import shown
    from othor.engine.models import DETECTING_KINDS, Run
    from othor.engine.store import RunFiles, read_json

    settings = settings if settings is not None else plugins.settings()
    if settings is None:
        return {}
    run = s.scalars(
        sa.select(Run)
        .where(Run.status.in_(("done", "partial")), Run.kind.in_(DETECTING_KINDS))
        .order_by(Run.number.desc())
        .limit(1)
    ).first()
    if run is None:
        return {}
    from othor.ontology import specs

    files = RunFiles(settings.runs_dir(run.company_id), run.id)
    doc = read_json(files.outputs / "forecasts.json") or {}
    row = specs.by_id(s, run.spec_id)
    metrics = dict((row.compiled if row else {}).get("metrics") or {})
    return {
        str(g["key"]): {**g, "unit": (metrics.get(g.get("metric")) or {}).get("unit")}
        for g in shown(doc)
        if g.get("key")
    }


def goal_short_by(g: Mapping[str, Any]) -> Any:
    """How far a goal's projection falls short of its target, in its own unit (0 or less: it
    meets it): the target less the projection for an 'at least' goal, the reverse for 'at most'."""
    from decimal import Decimal

    t, p = Decimal(str(g["target"])), Decimal(str(g["projection"]))
    return t - p if g.get("direction", "at_least") == "at_least" else p - t


def numbers_watched(points: Iterable[Any]) -> int:
    """Numbers watched (plans, owner 15 Dec 2026: metrics × parts): each number the night computed,
    once for each of its parts, from the run's own series (computed results, never source rows).
    A number not split by anything is one; split by 40 branches it is 40; split two ways it is the
    parts of both. The total beside its parts is not counted again, and grains (day, week, month)
    are the same number. The parts are those of each split's latest period (the night keeps its
    top values and "Other"), so a customer that left the top years ago isn't counted."""
    last: dict[tuple[str, str], Any] = {}
    values: dict[tuple[str, str, Any], set[str]] = {}
    metrics: set[str] = set()
    for p in points:
        metrics.add(p.metric)
        if not p.breakdown or p.breakdown_value is None:
            continue
        key = (p.metric, p.breakdown)
        if key not in last or p.period > last[key]:
            last[key] = p.period
        values.setdefault((p.metric, p.breakdown, p.period), set()).add(p.breakdown_value)
    parts: dict[str, int] = {}
    for (metric, breakdown), period in last.items():
        parts[metric] = parts.get(metric, 0) + len(values[(metric, breakdown, period)])
    return sum(max(1, parts.get(m, 0)) for m in metrics)
