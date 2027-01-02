# SPDX-License-Identifier: Apache-2.0
"""View models for Sweep (boards 5a–5f, 10i) and the finding panel (5b, 5c, 4f–4f3, 10p).

Everything shown comes from one run: its `finding` rows, its outputs (coverage, every detector
result), its steps and queries, the watch table. What the owner did since the run (snoozes and
mutes) is applied by `findings.overlay`, the one function every count reads. Numbers are
formatted here or in the templates through `othor.core.fmt`; nothing is computed from a model.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import re
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor import figures
from othor.briefs import values
from othor.charts.spec import Annotation, ChartSpec, Period, Series, Unit
from othor.connectors.models import RunQuery, Source
from othor.core import features, fmt, lead_icons, viewing
from othor.core.config import Settings
from othor.core.fmt import lower_first
from othor.core.models import Event
from othor.core.numbers import N
from othor.engine import findings as fnd
from othor.engine import holds, sweep_text, watches
from othor.engine.detectors import REGISTRY
from othor.engine.detectors.base import SeriesIndex
from othor.engine.models import DETECTING_KINDS, Finding, Proposal, Run, RunStep
from othor.engine.store import RunFiles, read_json
from othor.ontology import specs

RUNS_SHOWN = 7
STORE = "Othor AI’s analytics store, from the run’s stored series"
FULL_HISTORY_DAYS = 28  # changepoint and variance on a snapshot number (docs/04 §3)
# What each detector's test statistic measures, for the Test tab (4f). Read from the result;
# the words only name it.
STATISTIC: dict[str, tuple[str, str]] = {
    "net_hiding_gross": (
        "Offset ratio",
        "the parts’ moves against each other, over the net change",
    ),
    "changepoint": ("Test statistic", "the size of the shift against the series’ noise"),
    "concentration": ("Trend t", "the slope of the share over its standard error"),
    "cross_source": ("Unmatched", "records in one source with no match in the other"),
    "forecast_breach": ("z", "how far outside the forecast, in standard errors"),
}


def _months(text: str) -> str:
    """'2026-09 to 2026-10' in stored text → 'Sep 2026 to Oct 2026' for the page."""
    import re

    return re.sub(
        r"\b(\d{4})-(\d{2})\b",
        lambda m: f"{dt.date(int(m[1]), int(m[2]), 1):%b} {m[1]}",
        text,
    )


METHOD = {
    "net_hiding_gross": "Decomposition across a breakdown. Flags offsetting slices that each "
    "exceed the materiality floor while the total stays inside its usual range.",
    "changepoint": "PELT on the weekly series, then a Welch test of the weeks after against the "
    "weeks before the break.",
    "rising_variance": "F-test of the recent spread against the 12 weeks before (after a flat "
    "stretch, an exact test of the days that moved), per breakdown value, Bonferroni across them.",
    "broken_relationship": "Chow test: does the relationship before the break predict the weeks "
    "after it?",
    "lead_lag": "Rank correlation of week-to-week changes at each lag, against a seeded "
    "permutation null.",
    "concentration": "The top customers' share of the total against its own history.",
    "missing_records": "Each customer's invoice intervals as a log-normal; a gap beyond its "
    "95th percentile, or active customers silent for 90 days or more.",
    "process_artefact": "Binomial test of the events just under a threshold against just above.",
    "cross_source": "Keys on one side without a match on the other after the rule's lag; or the "
    "same measure from two sources compared period by period.",
    "bimodal_average": "Hartigan's dip test, then a two-group mixture chosen by BIC.",
}


BOARD_ORDER = (
    "net_hiding_gross",
    "changepoint",
    "concentration",
    "forecast_breach",
    "rising_variance",
    "broken_relationship",
    "cross_source",
    "missing_records",
    "lead_lag",
    "bimodal_average",
    "process_artefact",
)


def shipped() -> list[str]:
    """The detectors the product runs tonight (Forecast breach from M7, 5 Nov 2026), in the
    boards' order (5f, 10i)."""
    on = figures.checks_on()
    return [n for n in BOARD_ORDER if n in on] + sorted(on - set(BOARD_ORDER))


def _new(rv: RunView, detector: str) -> int:
    return sum(
        1
        for f in figures.open_findings(rv.shown)
        if f["detector"] == detector and f["change"] == "New"
    )


# --- the run being shown --------------------------------------------------------------------


@dataclass
class RunView:
    run: Run
    spec: Any  # the Spec row
    files: RunFiles
    doc: dict[str, Any]  # outputs.json["sweep"]
    results: list[dict[str, Any]]
    stored: list[dict[str, Any]]  # findings as the run sealed them
    shown: list[dict[str, Any]]  # with the snoozes and mutes active now
    counts: dict[str, int]
    today: dt.date
    series: SeriesIndex | None = None
    # Members 3.0 (0.50): the member's view (None: the whole company) and the night's results
    # before their part was taken, which their coverage counts read by place (a customer's)
    view: dict[str, Any] | None = None
    every_result: list[dict[str, Any]] | None = None

    @property
    def compiled(self) -> dict[str, Any]:
        return dict(self.spec.compiled)


# what a run was, in the owner's words (the runs menu, #39)
RUN_KIND = {"dry": "first run", "nightly": "nightly", "rerun": "run again", "manual": "read now"}


def detecting_runs(s: Session, n: int = RUNS_SHOWN) -> list[Run]:
    return list(
        s.scalars(
            sa.select(Run)
            .where(Run.status.in_(("done", "partial")), Run.kind.in_(DETECTING_KINDS))
            .order_by(Run.number.desc())
            .limit(n)
        )
    )


def load(s: Session, settings: Settings, run: Run, today: dt.date) -> RunView | None:
    files = RunFiles(settings.runs_dir(run.company_id), run.id)
    outputs = read_json(files.outputs_json) or {}
    doc = outputs.get("sweep")
    if not doc:
        return None
    spec = specs.one(s, run.spec_id)  # read once per page (Home speed, 8 Dec 2026)
    # fixes 0.42.1: each finding's words as shown today (text version 2, the sources' own names)
    from othor.briefs import shown_issue
    from othor.engine.replay import sealed_style

    # 0.53 (speed): the night's words are made once per page and shared with Home and the brief
    names = shown_issue.source_names(s, run.company_id)
    _, words = shown_issue.night_words(
        s,
        settings,
        run,
        spec.compiled,
        sealed_style(settings, run),
        # Home review #6 (owner, 7 Dec 2026): every source in words on the page, the owner's
        # name or its key in plain words ("the sales database"), never "sales_dw"
        names,
    )
    # 0.47.1: each check by its plain name ("Step change", never "Changepoint"); #444: a stored
    # chart's words name each source the same way (a new dict: the night's words are shared)
    stored = sorted((_chart_named(sweep_text.plain_label(f), names) for f in words), key=_order)
    # 0.51: each finding's tag, first night and nights open as the night's facts record says
    from othor import night_facts

    stored = sorted(
        night_facts.shown(night_facts.for_run(s, settings, run, briefs=False), stored), key=_order
    )
    results = read_json(files.outputs / "detection.json") or []
    from othor.core import viewing

    view = viewing.scope()
    every = results
    if view is not None:  # Members 2.0 (0.49): a member's run view holds their part only
        stored, results, doc = _in_view(view, dict(spec.compiled), stored, results, doc)
    shown = figures.findings_now(s, stored, today)
    live = watch_rows(s, doc)
    counts = figures.finding_counts(shown, live, doc["counts"])
    return RunView(
        run,
        spec,
        files,
        doc,
        results,
        stored,
        shown,
        counts,
        today,
        view=view,
        every_result=every if view is not None else None,
    )


def _chart_named(f: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    from othor.engine.finding_charts import named

    raw = f.get("chart")
    return {**f, "chart": named(raw, names)} if raw and names else f


def _in_view(
    view: dict[str, Any],
    spec: dict[str, Any],
    stored: list[dict[str, Any]],
    results: list[dict[str, Any]],
    doc: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """The run as a member sees it: their findings and the tests on their numbers and places;
    the checks' coverage keeps its counts, its named matches are left out
    (`othor.briefs.scope.in_view`)."""
    from othor.briefs.scope import in_view

    mine = [f for f in stored if in_view(view, "finding", f, spec)]
    tests = [r for r in results if in_view(view, "finding", r, spec)]
    return mine, tests, {**doc, "matches": []}


def _order(f: dict[str, Any]) -> tuple[Any, ...]:
    return (f["change"] != "New", -Decimal(f.get("money") or 0), f["fingerprint"])


def series_of(rv: RunView) -> SeriesIndex:
    if rv.series is None:
        from othor.web import run_cache

        rv.series = run_cache.series_index(rv.files.series)  # built once per run (M15.1)
    return rv.series


# --- 5a: summary, run line, tabs --------------------------------------------------------------


def summary(rv: RunView, s: Session) -> dict[str, Any]:
    spec = rv.compiled
    metrics = figures.metrics_active(spec)
    pairs = {(k, b) for k in metrics for b in spec["metrics"][k].get("breakdowns") or []}
    cov = rv.doc.get("coverage", [])
    nothing = [c for c in cov if c["detector"] in shipped() and c["status"] != "could_not_run"]
    nothing = [c for c in nothing if not _found(rv, c["detector"])]
    cnr = [c for c in cov if c["detector"] in shipped() and c["status"] == "could_not_run"]
    from othor.core.localtime import local_now
    from othor.core.models import Company

    company = s.scalars(sa.select(Company).where(Company.id == rv.run.company_id)).one()
    start = local_now(company, rv.run.started_at)
    parts = [f"Run #{rv.run.number:04d}", fmt.clock(start.time(), on=start.date())]
    c = rv.counts
    parts.append(f"{N.count(c['new'])} new")
    if c["needs_confirmation"]:
        parts.append(f"{N.count(c['needs_confirmation'])} needs confirmation")
    if nothing:
        parts.append(f"{N.count(len(nothing))} categories found nothing")
    # the same things the Coverage card lists under "Could not run": detectors, and the numbers
    # that need a source (5a, M12b)
    waiting = figures.metrics_waiting(spec)
    if cnr or waiting:
        parts.append(f"{N.count(len(cnr) + len(waiting))} could not run")
    rep = last_replay(s, rv.run.id)
    if rep is not None and rep.get("ok"):
        parts.append("replay identical")  # 5f
    return {
        "sources": figures.sources_in_use(spec),
        "metrics": len(metrics),
        "breakdowns": len(pairs),
        # Members 3.0: a member's tests are those on their part, by the same figure
        "tests": figures.tests_in_view(rv.doc, rv.results, spec=spec, scope=rv.view),
        "fdr": N.show(N.percent(q := Decimal(str(spec.get("detectors", {}).get("fdr_q", "0.01"))))),
        # the same rate in plain words (non-negotiable 10): "at most 1 in 100 could be chance"
        "chance": N.show(N.count(int((1 / q).to_integral_value()))) if q > 0 else "",
        "line": " · ".join(parts),
        "date": rv.run.run_date,
    }


def _found(rv: RunView, detector: str) -> int:
    return sum(1 for f in figures.open_findings(rv.shown) if f["detector"] == detector)


def tabs(rv: RunView, base: str) -> list[tuple[str, str]]:
    c = rv.counts
    return [
        (f"Findings · {N.count(c['findings'])}", f"{base}"),
        (f"Watching · {N.count(c['watching'])}", f"{base}&tab=watching"),
        (f"Suppressed · {N.count(c['suppressed'])}", f"{base}&tab=suppressed"),
        (f"Resolved · {N.count(c['resolved'])}", f"{base}&tab=resolved"),
    ]


# --- cards --------------------------------------------------------------------------------------


def chart_of(f: dict[str, Any]) -> ChartSpec | None:
    from othor.engine.finding_charts import shown as load

    raw = f.get("chart")
    return load(raw) if raw else None


def card_chart(rv: RunView | None, f: dict[str, Any]) -> ChartSpec | None:
    """The card's chart: the one stored with the finding, else (0.41) one drawn now from what
    the night stored (a forecast breach, an outside number that just moved), never stored."""
    stored = chart_of(f)
    if stored is not None or rv is None:
        return stored
    from othor.engine import sweep_charts

    got = sweep_charts.drawn(rv, f, card=True)
    return got.main if got else None


def page_charts(rv: RunView, f: dict[str, Any]) -> dict[str, Any]:
    """The finding page's chart(s): the stored one, else (0.41) drawn now, with its phone twin
    and a second chart under it (the lead bars)."""
    stored = chart_of(f)
    if stored is not None:
        return {"chart": stored, "chart_phone": None, "chart2": None, "drawn": False}
    from othor.engine import sweep_charts

    got = sweep_charts.drawn(rv, f)
    if got is None:
        return {"chart": None, "chart_phone": None, "chart2": None, "drawn": False}
    return {"chart": got.main, "chart_phone": got.phone, "chart2": got.second, "drawn": True}


def probe_files(rv: RunView) -> dict[str, Any]:
    """The run's stored probe files (inputs/probes_<source>.json), by source file name."""
    return {
        p.stem.removeprefix("probes_"): read_json(p) or {}
        for p in sorted(rv.files.inputs.glob("probes_*.json"))
    }


def also_found(rv: RunView) -> list[dict[str, Any]]:
    """0.41 (owner decision 3, 26 Nov 2026): what the checks found that carries no money (a
    lead, a pile-up under a limit, an average over two groups), in a quiet list on Sweep only,
    each with its chart. Never the brief or Home."""
    from othor.engine import sweep_charts

    if not any(r.get("detector") in sweep_charts.ALSO for r in rv.results):
        return []
    return sweep_charts.also_found(rv.results, rv.compiled, series_of(rv), probe_files(rv))


def card(f: dict[str, Any], number: int, rv: RunView | None = None) -> dict[str, Any]:
    w = f.get("text") or {}
    return {
        "number": f"{number:02d}",
        "fp": f["fingerprint"],
        "label": w.get("label", f["detector"]),
        "money": w.get("money", ""),
        "state": f["state"],
        "confidence": f.get("confidence"),
        "change": _change(f["change"]),
        "title": w.get("title", ""),
        "line": w.get("line", ""),
        "chart": card_chart(rv, f),
        "rows": _card_rows(w.get("rows")),
        "why": w.get("why_unseen"),
        "question": w.get("question"),
        "home_note": _home_note(f, w),
        "detector": f["detector"],
        # a plug-in's icon before the title (External Signals, style C), looked up, not stored
        "icon": lead_icons.for_finding(f),
    }


def _change(tag: str) -> tuple[str, int | None]:
    if tag == "Came back":  # resolved within the week, firing again (findings.CAME_BACK)
        return ("back", None)
    if tag.startswith("Open · day "):
        return ("open", int(tag.rsplit(" ", 1)[1]))
    return (tag.lower(), None)


def _rows(r: dict[str, Any] | None, n: int) -> dict[str, Any] | None:
    if not r:
        return None
    rows = r["rows"][:n]
    keep = [i for i in range(len(r["headers"])) if any(str(x[i]) for x in rows)]
    return {
        **r,
        "headers": [r["headers"][i] for i in keep],
        "rows": [[x[i] for i in keep] for x in rows],
        "more": max(int(r.get("total", 0)) - n, 0),
    }


def _card_rows(r: dict[str, Any] | None) -> dict[str, Any] | None:
    """The card shows three rows of the first, second and last columns (5a); the panel all."""
    out = _rows(r, 3)
    if not out or len(out["headers"]) <= 3:
        return out
    pick = [0, 1, len(out["headers"]) - 1]
    return {
        **out,
        "headers": [out["headers"][i] for i in pick],
        "rows": [[row[i] for i in pick] for row in out["rows"]],
    }


def _home_note(f: dict[str, Any], w: dict[str, Any]) -> str | None:
    if f["state"] != "needs_confirmation":
        return None
    to = (w.get("question") or {}).get("to") or []
    if not to:
        return None
    first = [o["name"].split(" ")[0] for o in to]
    return "Added to Home as a question for " + " and ".join(first)


def finding_cards(rv: RunView) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(new, open before): the open findings, each group by money."""
    live = figures.open_findings(rv.shown)
    new = [f for f in live if f["change"] == "New"]
    old = [f for f in live if f["change"] != "New"]

    def by_money(xs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(xs, key=lambda f: (-Decimal(f.get("money") or 0), f["fingerprint"]))

    out_new = [card(f, i + 1, rv) for i, f in enumerate(by_money(new))]
    out_old = [card(f, len(new) + i + 1, rv) for i, f in enumerate(by_money(old))]
    return out_new, out_old


# --- Coverage (5a), detectors checked tonight (5f, 10i) ------------------------------------


def coverage(rv: RunView) -> dict[str, list[dict[str, Any]]]:
    spec = rv.compiled
    cov = {c["detector"]: c for c in rv.doc.get("coverage", []) if c["detector"] in shipped()}
    clean: list[dict[str, Any]] = []
    cnr: list[dict[str, Any]] = []
    supp: list[dict[str, Any]] = []
    for name in shipped():
        c = cov.get(name)
        if c is None:
            continue
        label = sweep_text.name_of(name)
        if c["status"] == "could_not_run":
            cnr.append(
                {
                    "label": label,
                    "text": sweep_text.NEEDS.get(c.get("needs") or "", ""),
                    "action": None,
                }
            )
        elif not _found(rv, name):
            clean.append({"label": label, "text": sweep_text.checked(c, 0)})
    for key in figures.metrics_waiting(spec):
        m = spec["metrics"][key]
        cnr.append(
            {
                "label": m.get("name") or key,
                "text": m.get("needs") or "Needs a source",
                "action": ("Open the number", f"/ontology?metric={key}")
                if (m.get("unread") or {}).get("use") == "personal"
                else ("Connect a source", "/sources?panel=add"),
            }
        )
    # one item per known pattern, naming the metrics and periods it covered (5 Nov 2026)
    groups: dict[str, dict[str, Any]] = {}
    for r in rv.results:
        why = r.get("reason") or ""
        if not why.startswith("suppressed by "):
            continue
        cov = (r.get("slots") or {}).get("covered") or {}
        g = groups.setdefault(why, {"cov": cov, "metrics": {}})
        g["metrics"].setdefault(r["metric"], []).append(_period_label(r, cov))
    for why, g in groups.items():
        parts = []
        rows = []
        for metric, periods in g["metrics"].items():
            name = (spec["metrics"].get(metric, {}).get("name") or metric).lower()
            uniq = list(dict.fromkeys(p for p in periods if p))
            parts.append(f"{name} ({', '.join(uniq)})" if uniq else name)
            rows.append((name[:1].upper() + name[1:], ", ".join(uniq)))
        when = g["cov"].get("answered_on")
        tail = "known pattern" + (
            f", confirmed {fmt.day_month(dt.date.fromisoformat(when))}" if when else ""
        )
        label = why.removeprefix("suppressed by ")
        # the nights a finding was open before the answer covered it (decided 5 Nov 2026)
        history = [
            "open "
            + fmt.day_range(
                dt.date.fromisoformat(f["covered"]["open_from"]),
                dt.date.fromisoformat(f["covered"]["open_to"]),
            )
            + " before the answer"
            for f in rv.shown
            if f["status"] == "covered"
            and f["covered"].get("by") == label
            and f["covered"].get("open_from")
        ]
        supp.append(
            {
                "label": label,
                "text": " · ".join([", ".join(parts), tail, *dict.fromkeys(history)]),
                "tail": " · ".join([tail, *dict.fromkeys(history)]),
                "metrics": parts,
                # 0.33: how many findings the pattern kept out, and each number with its dates
                "count": sum(len(p) for p in g["metrics"].values()),
                "rows": rows,
            }
        )
    return {"clean": clean, "could_not_run": cnr, "suppressed": supp}


def _period_label(r: dict[str, Any], cov: dict[str, Any]) -> str:
    start = dt.date.fromisoformat(r["window"][0])
    grain = (r.get("slots") or {}).get("grain")
    if grain == "week" or r["detector"] != "forecast_breach":
        kind = "catch-up week" if cov.get("settle") else "week"
        return f"{kind} of {fmt.day_month(start)}" if grain == "week" else fmt.day_month(start)
    return start.strftime("%B")


STATUS = {"ran": "Running", "partly": "Partly", "could_not_run": "Could not run"}
STATUS_KIND = {"ran": "on", "partly": "partly", "could_not_run": "off"}
# what each need asks of the owner, in the table's words (M15.2, owner's design 12 Nov 2026)
NEEDS_SHORT = {
    "entity": "Needs your customer list",
    "reconcile": "Needs to know which records should match",
    "pair": "Needs two numbers that move together",
    "threshold": "Needs an approval limit",
    "distribution": "Needs each order's value",
}


# 0.43 (the tester's Sweep): a check that couldn't run with no record to ask for says why, in
# plain words, and the next step: what kind of number it needs, or that it waits for history
NO_NUMBER = {
    "net_hiding_gross": (
        "Needs a ₹ number split by region, plant or another short list",
        ("Add a breakdown →", "/ontology?panel=othor&subject=ontology"),
    ),
    "rising_variance": (
        "Needs an average or rate counted each day, like days to deliver",
        ("Add a number →", "/ontology?panel=othor&subject=ontology:add"),
    ),
    "changepoint": (
        "Needs a number with weekly history",
        ("Add a number →", "/ontology?panel=othor&subject=ontology:add"),
    ),
}


def cannot_run_why(name: str, c: dict[str, Any]) -> tuple[str, tuple[str, str] | None]:
    """(why, the next step) for a check that couldn't run without a missing record: numbers it
    could test but not yet (history), or none of the kind it tests."""
    if int(c.get("eligible_total") or 0) > 0:
        return "Waiting for more history; turns on by itself as the weeks complete", None
    why, step = NO_NUMBER.get(
        name,
        (
            "None of your numbers is of the kind this check tests",
            ("Add a number →", "/ontology?panel=othor&subject=ontology:add"),
        ),
    )
    return why, step


def open_needs(s: Session) -> dict[str, Any]:
    """{need: its question} for the needs questions still waiting (open or set aside)."""
    from othor.ontology.models import Question
    from othor.ontology.questions import NEEDS_QUESTIONS, _fingerprint

    fps = {_fingerprint("needs", n): n for n in NEEDS_QUESTIONS}
    rows = s.scalars(
        sa.select(Question).where(Question.fingerprint.in_(fps), Question.status == "open")
    ).all()
    return {fps[q.fingerprint]: q for q in rows}


def detector_rows(rv: RunView, s: Session | None = None) -> list[dict[str, Any]]:
    """The detectors table (M15.2; was 5f, 10i): one row per shipped detector, in plain words.
    A check waiting on the owner links to its question, answered in place on Sweep; one waiting
    on history says when it turns on by itself."""
    cov = {c["detector"]: c for c in rv.doc.get("coverage", [])}
    places = entity_places(rv) if rv.view is not None else {}
    asked = open_needs(s) if s is not None else {}
    early = first_days(rv, s) if s is not None else None
    full_from = early["full_from"] if early else None
    out = []
    core_names = shipped()
    # a plug-in's check (External Signals' Outside) joins the list on a night it ran (owner,
    # 21 Nov 2026: "make it 12 including external signals")
    names = core_names + sorted(n for n in cov if n not in core_names)
    for name in names:
        c = cov.get(name)
        if c is None:
            continue
        status = STATUS[c["status"]]
        missing, action = "", None
        covers = sweep_text.count(c["checked"], c["unit"])
        if rv.view is not None:  # Members 3.0: what the check tested in their part
            out.append(_member_row(rv, name, c, status, places, core_names))
            continue
        if c["status"] == "partly":
            short = max(int(c.get("eligible_total", 0)) - int(c.get("checked", 0)), 0)
            covers = (
                f"{N.count(c['checked'])} of {sweep_text.count(c['eligible_total'], c['unit'])}"
            )
            missing = f"{N.count(short)} still building history"
            if c.get("notes"):
                missing = "; ".join(c["notes"])
            elif full_from is not None:
                missing += f" · turns on fully around {fmt.day_month(full_from)}"
        elif c["status"] == "could_not_run":
            covers = ""
            need = c.get("needs") or ""
            q = asked.get(need)
            missing = sweep_text.NEEDS.get(need, "")
            if q is not None:  # answered in place on Sweep (owner, 13 Nov 2026)
                missing = NEEDS_SHORT.get(need) or missing
                action = (
                    "Answer 1 question →",
                    f"/sweep?run={rv.run.number}&panel=othor&subject=questions",
                )
            elif need in NEEDS_SHORT:  # set aside or not asked: still says how to give it
                missing = NEEDS_SHORT[need]
                action = ("Tell Othor AI →", "/ontology?panel=othor&subject=ontology")
            if not missing:  # 0.43: every "Could not run" says why and the next step
                missing, action = cannot_run_why(name, c)
        out.append(
            {
                "key": name,
                "label": sweep_text.name_of(name),
                "short": sweep_text.short_of(name),
                "catches": sweep_text.CATCHES.get(name)
                or (sweep_text.OUTSIDE_WORDS["catches"] if name == sweep_text.OUTSIDE else ""),
                "status": status,
                "kind": STATUS_KIND[c["status"]],
                "covers": covers,
                "missing": missing,
                "action": action,
                "result": sweep_text.checked(c, _new(rv, name)),
                "plugin": name not in core_names,
            }
        )
    # Outside grey while it waits for a link, only where External Signals is on (owner, 4 Dec
    # 2026: only checks that are switched on count; was always 12 from 21 Nov)
    if sweep_text.OUTSIDE not in names and figures.outside_on():
        row = _outside_off()
        if rv.view is not None and row["action"]:  # linking an outside number is an admin's
            row = {**row, "missing": f"{row['missing']} · {ADMIN_STEP}", "action": None}
        out.append(row)
    return out


ADMIN_STEP = "an admin sets this up"


def entity_places(rv: RunView) -> dict[str, dict[str, dict[str, Any]]]:
    """Each customer's places as the night stored them (breakdown → name → its other
    breakdowns' values, from the customer check's inputs): what puts a customer in a member's
    part for their coverage counts. Names and places only, never a row's figures."""
    spec = rv.compiled
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for f in probe_files(rv).values():
        for key, rows in ((f or {}).get("entities") or {}).items():
            ent = (spec.get("entities") or {}).get(key) or (
                (spec.get("probes") or {}).get("entities") or {}
            ).get(key)
            attrs = list((ent or {}).get("attributes") or [])
            if not attrs:
                continue
            got = out.setdefault(key, {})
            for row in rows or []:
                if row and row[0]:
                    got[str(row[0])] = {
                        a: row[4 + i] for i, a in enumerate(attrs) if len(row) > 4 + i
                    }
    return out


def _member_row(
    rv: RunView,
    name: str,
    c: dict[str, Any],
    status: str,
    places: dict[str, dict[str, dict[str, Any]]],
    core_names: list[str],
) -> dict[str, Any]:
    """A check's row as a member sees it (Members 3.0, screen i): its coverage counted over their
    part by the same figure the admins' row reads (`figures.check_coverage`), the place named
    for customers; a step only an admin can take reads "an admin sets this up"."""
    from othor.briefs.scope import only_of

    n, _ = figures.check_coverage(
        c, rv.every_result or rv.results, spec=rv.compiled, scope=rv.view, places=places
    )
    covers, missing = "", ""
    if c["status"] != "could_not_run":
        covers = sweep_text.count(n, c["unit"]) if n else "Nothing in your part"
        where = [v for vs in only_of(rv.view).values() for v in vs]
        if n and str(c.get("unit")) in ("entities", "customers") and where:
            covers += " · " + ", ".join(where)
        if c["status"] == "partly":
            missing = "Some series still building history"
    else:
        need = c.get("needs") or ""
        missing = NEEDS_SHORT.get(need) or sweep_text.NEEDS.get(need, "")
        if not missing:
            missing, _step = cannot_run_why(name, c)
        missing = f"{missing} · {ADMIN_STEP}"
    return {
        "key": name,
        "label": sweep_text.name_of(name),
        "short": sweep_text.short_of(name),
        "catches": sweep_text.CATCHES.get(name)
        or (sweep_text.OUTSIDE_WORDS["catches"] if name == sweep_text.OUTSIDE else ""),
        "status": status,
        "kind": STATUS_KIND[c["status"]],
        "covers": covers,
        "missing": missing,
        "action": None,
        "result": sweep_text.checked(c, _new(rv, name)),
        "plugin": name not in core_names,
    }


def _outside_off() -> dict[str, Any]:
    """External Signals' check on a night it didn't run: with the feature, it waits for a link;
    without it, it says where it comes from."""
    on = sweep_text.has_words(sweep_text.OUTSIDE)
    name = sweep_text.OUTSIDE
    return {
        "key": name,
        "label": sweep_text.LABELS.get(name) or sweep_text.OUTSIDE_WORDS["label"],
        "short": sweep_text.short_of(name) if on else sweep_text.OUTSIDE_WORDS["short"],
        "catches": sweep_text.OUTSIDE_WORDS["catches"],
        "status": "Not on",
        "kind": "off",
        "covers": "",
        "missing": "Needs an outside number linked to one of yours"
        if on
        else "Comes with External Signals (Enterprise Edition)",
        "action": ("Link one →", "/signals") if on else None,
        "result": "",
        "plugin": True,
    }


def strip(rv: RunView, s: Session) -> dict[str, Any]:
    """The status strip (M15.2): "Total 11 detectors. 3 activated. 8 inactive. 0 suppressed." and
    one square bar per detector, its short name under it and a card behind it (M15.7b);
    suppressed is the Suppressed tab's count."""
    rows = detector_rows(rv, s)
    asked = open_needs(s) if rv.view is None else {}  # answering is an admin's step
    unlock = sum(1 for r in rows if r["action"] and not r.get("plugin"))
    n = figures.checks(rv.doc.get("coverage", []))
    return {
        "total": n["total"],
        "active": n["ran"],
        "inactive": n["could_not_run"],
        "suppressed": rv.counts["suppressed"],
        "segments": rows,
        "questions": len(asked),
        "unlock": unlock,
    }


def strip_info(st: dict[str, Any]) -> str:
    """The checks' (i): what a check is, what couldn't run means, and what answering would do."""
    text = (
        "Each check is one way Sweep tests your numbers every night. Couldn’t run means it could "
        "not run tonight: it needs something from you (a customer list, two numbers that move "
        "together, an approval limit) or more history. Suppressed findings matched a pattern "
        "you told Othor AI about, or you snoozed or muted them."
    )
    if st["questions"]:
        n = st["questions"]
        text += (
            f" Answer {N.count(n)} question{'s' if n != 1 else ''} to turn on up to "
            f"{N.count(st['unlock'])} more."
        )
    return text


def finding_rows(rv: RunView, s: Session) -> list[dict[str, Any]]:
    """Sweep's findings (M15.2): every finding open after the run, one column, in the brief
    ranking's order (money, then how soon it bites), each with the brief it is in."""
    from othor.briefs.rank import score

    spec = rv.compiled
    live = figures.open_findings(rv.shown)
    live.sort(key=lambda f: (-score(f, spec, rv.run.run_date), f["fingerprint"]))
    briefs: dict[str, str] = {}
    if features.BRIEFS:
        from othor.web import brief_view as bvw

        briefs = bvw.fp_briefs(s, rv.run)
    out = []
    for i, f in enumerate(live):
        c = card(f, i + 1, rv)  # 0.61.0: each row with its chart, in the white space
        name = briefs.get(f["fingerprint"])
        c["brief"] = (
            None if not name else name if name.lower().endswith("brief") else f"{name} brief"
        )
        out.append(c)
    return out


def _history(rv: RunView) -> tuple[list[dict[str, Any]], list[dt.date]]:
    """(the listed snapshot numbers still under 28 days of points, the first real snapshot of
    each): what "metrics with enough history" and the history note count (10i, M15.2)."""
    spec = rv.compiled
    series = series_of(rv)
    as_of = rv.run.run_date - dt.timedelta(days=1)
    snaps = [k for k in spec.get("order", []) if spec["metrics"][k].get("kind") == "snapshot"]
    real_start: list[dt.date] = []
    short = []
    for key in snaps:
        sr = series.get(key, "day")
        if sr is None:
            continue
        real = [p for p, rec in zip(sr.periods, sr.reconstructed, strict=True) if not rec]
        if real:
            real_start.append(min(real))
        days = (as_of - min(sr.periods)).days + 1 if sr.periods else 0
        m = spec["metrics"][key]
        if days < FULL_HISTORY_DAYS and figures.is_listed(m):
            start = min(sr.periods)
            short.append(
                {
                    "key": key,
                    "name": m.get("name") or key,
                    "why": _why_short(m),
                    "history": f"{N.count(days)} day{'s' if days != 1 else ''}",
                    "ready": start + dt.timedelta(days=FULL_HISTORY_DAYS),
                }
            )
    return short, real_start


def history_counts(rv: RunView) -> dict[str, int]:
    """The first of Sweep's three numbers: metrics with enough history (M15.2), every night; a
    member's over the numbers in their part (Members 3.0), by the same figure."""
    short, _ = _history(rv)
    listed = figures.metrics_active(rv.compiled, scope=rv.view)
    short = [x for x in short if x["key"] in listed]
    return {"ok": len(listed) - len(short), "all": len(listed)}


def first_days(rv: RunView, s: Session) -> dict[str, Any] | None:
    """10i: while the company's own nightly snapshots are young. "Day N" counts from its first
    real (not back-filled) snapshot; a number is still building history while it has under 28
    days of points (back-filled ones count: they are graded Assessed at most, docs/04)."""
    short, real_start = _history(rv)
    if not real_start:
        return None
    as_of = rv.run.run_date - dt.timedelta(days=1)
    day = (as_of - min(real_start)).days + 1
    cov = [c for c in rv.doc.get("coverage", []) if c["detector"] in shipped()]
    partly = [c for c in cov if c["status"] == "partly"]
    if day > FULL_HISTORY_DAYS or not (short or partly):
        return None
    first = min(real_start)
    full = max((x["ready"] for x in short), default=first + dt.timedelta(days=FULL_HISTORY_DAYS))
    return {"day": day, "short": short, "full_from": full, "partly": len(partly)}


def _why_short(m: dict[str, Any]) -> str:
    label = str(m.get("source_label") or "")
    if "derived" in label:
        return "Uses a snapshot number"
    if label.startswith("Google Sheets"):
        return "The sheet keeps today only"
    return "Its source keeps the current state only"


# --- Watching, Suppressed, Resolved -------------------------------------------------------


def watch_rows(s: Session, doc: dict[str, Any]) -> list[dict[str, Any]]:
    """The watches the run evaluated, still active now (`figures.watching`)."""
    return figures.watching(s, doc)


def watching(rv: RunView, s: Session) -> list[dict[str, Any]]:
    out = []
    for w in watch_rows(s, rv.doc):
        unit = (w["row"].indicator or {}).get("kind")
        out.append(
            {
                "id": w["id"],
                "label": w["label"],
                "alert": f"{_sign(w['direction'])} {_ind_value(w['threshold'], unit)}",
                "today": _ind_value(w["value"], unit) if w["value"] is not None else "—",
                "status": w["status"],
                "direction": w["direction"],
                "owner": w["owner_name"],
                "since": figures.watching_since(w, rv.run.run_date),
            }
        )
    # breached first, then the rest; oldest first within each (5e, M12b)
    return sorted(out, key=lambda x: (x["status"] != "breached", x["since"]))


def _sign(direction: str) -> str:
    return ">" if direction == "above" else "<"


def _ind_value(v: Any, kind: str | None) -> str:
    from othor.briefs.values import indicator_text

    return indicator_text(v, kind)


SHOW_FIRST = 5  # Suppressed: each section shows five, then "Show all N" in place (0.33)


def suppressed(rv: RunView, s: Session) -> dict[str, Any]:
    """Sweep › Suppressed (0.33, owner's previews of 22 Nov 2026): your snoozes and mutes
    (snoozed first, the soonest back on top; then muted, the newest first), each with when, where
    it was done and Undo; the findings your Business Model's known patterns kept out, one group
    per pattern with its count; Othor AI's proposed patterns, each to review on Home."""
    from othor.engine.models import Mute, Snooze

    found = [f for f in rv.shown if f["status"] in fnd.HELD]
    fps = [f["fingerprint"] for f in found]
    snz: dict[str, Any] = {}
    mut: dict[str, Any] = {}
    if fps:
        snz = {
            r.fingerprint: r
            for r in s.scalars(
                sa.select(Snooze).where(
                    Snooze.fingerprint.in_(fps), Snooze.ended_at.is_(None), holds.seen(Snooze)
                )
            )
        }
        mut = {
            r.fingerprint: r
            for r in s.scalars(
                sa.select(Mute).where(
                    Mute.fingerprint.in_(fps), Mute.ended_at.is_(None), holds.seen(Mute)
                )
            )
        }
    origin = holds.origins(s, [r.id for r in (*snz.values(), *mut.values())])
    briefs = _brief_names(s, list(origin.values()))
    held = []
    for f in found:
        fp = f["fingerprint"]
        snoozed = f["status"] == "snoozed"
        row = snz.get(fp) if snoozed else mut.get(fp)
        if snoozed:
            until = dt.date.fromisoformat(f["snoozed_until"])
            how, order = f"Snoozed until {fmt.day_month(until)}", (0, until.toordinal())
        else:
            on = fmt.local(row.created_at).date() if row is not None else None
            how = f"Muted on {fmt.day_month(on)}" if on else "Muted"
            order = (1, -(on.toordinal() if on else 0))
        held.append(
            {
                "fp": fp,
                "title": (f.get("text") or {}).get("title", f["metric"]),
                "kind": "snooze" if snoozed else "mute",
                "how": how,
                "where": _where(origin.get(str(row.id)) if row is not None else None, briefs),
                "order": order,
            }
        )
    held.sort(key=lambda h: h["order"])
    props = [
        {"text": p.text, "href": "/ontology#proposals"}
        for p in s.scalars(
            sa.select(Proposal)
            .where(Proposal.kind == "suppression", Proposal.status == "open")
            .order_by(Proposal.created_at)
        )
    ]
    groups = coverage(rv)["suppressed"]
    return {
        "by_ontology": groups,
        "held": held,
        "proposals": props,
        "snoozed": sum(h["kind"] == "snooze" for h in held),
        "muted": sum(h["kind"] == "mute" for h in held),
        "hidden": sum(g.get("count", 0) for g in groups),
        "first": SHOW_FIRST,
    }


def _brief_names(s: Session, origins: list[str]) -> dict[str, str]:
    ids = []
    for o in origins:
        if o.startswith("brief-"):
            try:
                ids.append(uuid.UUID(o[6:]))
            except ValueError:
                continue
    if not ids:
        return {}
    from othor.briefs.models import Brief

    return {f"brief-{b.id}": b.name for b in s.scalars(sa.select(Brief).where(Brief.id.in_(ids)))}


def _where(origin: str | None, briefs: dict[str, str]) -> str:
    """Where a hold was made, in plain words; nothing for a hold made before 0.33."""
    if not origin:
        return ""
    if origin in ("action-plan", "what-to-do"):
        return "from the action plan"
    if origin == "sweep":
        return "from Sweep"
    if origin == "smaller":  # Sweep › Smaller changes (0.42)
        return "from Smaller changes"
    name = briefs.get(origin)
    if not name:
        return "from a brief"
    return f"from the {name}" if name.lower().endswith("brief") else f"from the {name} brief"


def resolved(rv: RunView) -> list[dict[str, Any]]:
    return [
        {
            "title": (f.get("text") or {}).get("title", f["metric"]),
            "label": (f.get("text") or {}).get("label", f["detector"]),
            "on": dt.date.fromisoformat(f["resolved"]["date"]),
            "how": fnd.shown_reason(f["resolved"]["reason"]),
            "into": f["resolved"].get("into"),
            # the finding panel review (owner, 7 Dec 2026): a resolved finding opens its panel
            "fp": f["fingerprint"],
        }
        for f in rv.shown
        if f["status"] == "resolved"
    ]


# --- the finding panel (5b, 5c, 4f–4f3, 10p) ---------------------------------------------------

PANEL_TABS = ("finding", "test", "metric", "sql", "run")


def finding(rv: RunView, fp: str) -> dict[str, Any] | None:
    return next((f for f in rv.shown if f["fingerprint"] == fp), None)


# the finding panel review (owner, 7 Dec 2026): Details holds the record tabs, in this order
DETAIL_TABS = (
    ("test", "How it’s calculated"),
    ("metric", "The number"),
    ("sql", "Query"),
    ("run", "Run"),
)


def latest_number(s: Session) -> int | None:
    """The newest detecting run's number (the run Sweep opens on)."""
    return s.scalar(
        sa.select(sa.func.max(Run.number)).where(
            Run.status.in_(("done", "partial")), Run.kind.in_(DETECTING_KINDS)
        )
    )


def held(f: dict[str, Any]) -> dict[str, str] | None:
    """A snoozed or muted finding as its panel says it (the finding panel review, 7 Dec 2026):
    the head's tag and the foot's undo, never "Open · day 4" with Snooze offered again."""
    if f.get("status") == "snoozed" and f.get("snoozed_until"):
        until = dt.date.fromisoformat(str(f["snoozed_until"])[:10])
        return {
            "kind": "snooze",
            "tag": f"Snoozed until {fmt.day_month(until)}",
            "undo": "Undo snooze",
        }
    if f.get("status") == "muted":
        return {"kind": "mute", "tag": "Muted", "undo": "Undo mute"}
    if f.get("status") == "resolved" and (f.get("resolved") or {}).get("date"):
        # opened from Sweep's Resolved tab: said in the head, nothing to snooze or watch
        on = dt.date.fromisoformat(str(f["resolved"]["date"])[:10])
        return {"kind": "resolved", "tag": f"Resolved on {fmt.day_month(on)}", "undo": ""}
    return None


def can_watch(rv: RunView, f: dict[str, Any]) -> bool:
    """Whether the finding has a number to watch each night (an action that can't run is hidden:
    Watch is offered only then)."""
    try:
        return watches.draft(f, series_of(rv), rv.compiled) is not None
    except Exception:  # a finding whose series is gone: nothing to watch
        return False


def all_rows(f: dict[str, Any]) -> dict[str, Any] | None:
    """Every row behind the panel's top rows ("Show all 27 accounts", in place): the stored table
    when it holds them all, else the drill's accounts (name and change, one unit per column)."""
    w = f.get("text") or {}
    r = w.get("rows")
    if not r or not r.get("rows"):
        return None
    total = int(r.get("total") or 0)
    if len(r["rows"]) >= total > 5:
        return _rows(r, len(r["rows"]))
    d = (f.get("slots") or {}).get("drill") or {}
    every = d.get("rows") or []
    if len(every) > len(r["rows"]):
        col = sweep_text.change_col([a["change"] for a in every])
        return {
            "headers": ["Account", "Change"],
            "rows": [[a["name"], c] for a, c in zip(every, col, strict=True)],
            "noun": r.get("noun") or "accounts",
            "total": len(every),
        }
    return None


def panel(
    rv: RunView,
    s: Session,
    f: dict[str, Any],
    tab: str,
    where: str | None = None,
    readonly: bool = False,
) -> dict[str, Any]:
    """The finding panel. `where`: the page it opened over ("Leadership brief · Wed 4 Nov");
    Sweep's own is "Sweep · Wed 4 Nov" (no run number in plain copy, the finding panel review:
    the run sits behind the foot's (i) and on the Run tab). `readonly`: a recipient's link or the
    owner's preview of it, with no actions."""
    from othor.core import plugins

    w = f.get("text") or {}
    # 0.45: a plug-in's tabs, after ours; #468: only those that have something for this finding
    extra = {t.key: t for t in plugins.finding_tabs() if t.shows(f.get("detector"))}
    latest = latest_number(s) if s is not None else rv.run.number
    old = latest is not None and rv.run.number < latest
    # read-only (owner, 7 Dec 2026): a recipient sees no Query and no Run (SQL, database names);
    # a member neither (owner, 25 Dec 2026), whatever address they type
    details = DETAIL_TABS[:2] if readonly or viewing.scope() is not None else DETAIL_TABS
    own = ("finding", *(k for k, _ in details))
    base = {
        "fp": f["fingerprint"],
        "tab": tab if tab in own or tab in extra else "finding",
        "extra_tabs": [(t.key, t.label, t.after, t.chips is not None) for t in extra.values()],
        "detail_tabs": details,
        "state": f["state"],
        "confidence": f.get("confidence"),
        "change": _change(f["change"]),
        "label": w.get("label", f["detector"]),
        "money": w.get("money", ""),
        "title": w.get("title", ""),
        "icon": lead_icons.for_finding(f),  # style C: an outside number's kind
        "context": " · ".join(
            x
            for x in (
                *((where,) if where else ("Sweep", fmt.date_short(rv.run.run_date))),
                w.get("consequence")
                if f["state"] == "needs_confirmation"
                else (f"Why it matters · {w['consequence']}" if w.get("consequence") else ""),
            )
            if x
        ),
        "status": f["status"],
        "held": held(f),
        "readonly": readonly,
        "footer": footer(rv, s),
        # 0.33: the foot's run line in plain words; its details behind the (i)
        "run_number": rv.run.number,
        "run_label": "The run of " + fmt.date_short(rv.run.run_date) if old else "Last night’s run",
        "run_word": run_word(rv, s),
        "run_detail": run_detail(rv, s),
        # already watched (matched by what is watched, not only the finding it came from): the
        # foot says so instead of offering Watch (0.33)
        "watching": watching_text(s, f) if s is not None else "",
    }
    if base["tab"] == "finding":
        hist, later = history(s, f, rv.run if old else None) if s is not None else ([], "")
        base["can_watch"] = not base["watching"] and can_watch(rv, f)
        base["body"] = {
            "line": w.get("line", ""),
            "why": w.get("why_unseen"),
            # the stored chart, else (0.41) one drawn now, its phone twin and a second under it
            **(
                {"chart": None, "chart_phone": None, "chart2": None}
                if f["state"] == "needs_confirmation"
                else page_charts(rv, f)
            ),
            "rows": _rows(w.get("rows"), 5),
            "all_rows": all_rows(f),
            "reasons": w.get("reasons", []),
            "measured": w.get("measured", []),
            "settle": w.get("settle", []),
            "question": ask_for(rv, f),
            "home_note": _home_note(f, w),
            "nd": f["state"] == "not_determinable",
            "nc": f["state"] == "needs_confirmation",
            "history": hist,
            "later": later,
        }
    elif base["tab"] == "test":
        base["body"] = test_tab(rv, s, f)
    elif base["tab"] == "metric":
        base["body"] = metric_tab(rv, s, f)
    elif base["tab"] == "sql":
        base["body"] = sql_tab(rv, s, f)
    elif base["tab"] in extra:
        t = extra[base["tab"]]
        base["body"] = t.body(rv, s, f)
        base["plugin_template"] = t.template
    else:
        base["body"] = run_tab(rv, s)
    return base


def supporting(rv: RunView, f: dict[str, Any]) -> list[str]:
    """Supporting evidence (decided 5 Nov 2026): a weekly forecast breach on the finding's
    metric inside its window that is outside its band but didn't pass on its own (P1's week of
    12 Oct). Listed on the Test tab, never under "Also seen by": that is for passed tests."""
    if f["detector"] == "forecast_breach" or f.get("breakdown_value"):
        return []
    start, end = (dt.date.fromisoformat(x) for x in f["window"])
    out = []
    for r in rv.results:
        sl = r.get("slots") or {}
        if (
            r["detector"] != "forecast_breach"
            or r["passed"]
            or r["metric"] != f["metric"]
            or sl.get("grain") != "week"
            or r.get("money") is None
            or not (start <= dt.date.fromisoformat(r["window"][0]) <= end)
            or (r.get("reason") or "").startswith("suppressed by ")
        ):
            continue
        q = Decimal(str(r["q_value"])) if r.get("q_value") is not None else None
        side = "under" if r["direction"] == "down" else "over"
        out.append(
            f"Forecast breach · week of {fmt.day_month(dt.date.fromisoformat(sl['period']))}: "
            f"{sweep_text.money(sl['actual'])} against its 80% band "
            f"{sweep_text.money(sl['lower'])} – {sweep_text.money(sl['upper'])}, "
            f"{sweep_text.money(r['money'])} {side}"
            + (f" (q = {N.number(q):.3}, not significant on its own)" if q else "")
        )
    return out


def _result(rv: RunView, f: dict[str, Any]) -> dict[str, Any] | None:
    """The stored test result behind a finding (its gates' values)."""
    return next(
        (
            r
            for r in rv.results
            if r["passed"] or r.get("reason", "").startswith(("snoozed", "muted"))
            if r["detector"] == f["detector"]
            and r["series"] == f["series"]
            and sorted(r["entities"]) == f["entities"]
        ),
        None,
    )


def _basis(text: str, spec: dict[str, Any]) -> str:
    """A stored money basis in the owner's words: metric keys become their names, full dates
    "10 Aug 2026", months "Sep 2026"; the first letter up (M15.3)."""
    import re

    names = {k: str(m.get("name") or k) for k, m in spec.get("metrics", {}).items()}
    text = re.sub(
        r"\b(\d{4})-(\d{2})-(\d{2})\b",
        lambda m: fmt.day_month_year(dt.date(int(m[1]), int(m[2]), int(m[3]))),
        text,
    )
    text = re.sub(r"\b[a-z][a-z0-9_]*_[a-z0-9_]+\b", lambda m: names.get(m[0], m[0]).lower(), text)
    return _first_up(_months(text))


def _first_up(text: str) -> str:
    """'the fall in South, Sep 2026 …' → 'The fall in South, …': names keep their case."""
    return text[:1].upper() + text[1:]


def _small(v: Any) -> str:
    """p and q values: 4 places, or "below 0.0001"."""
    d = Decimal(str(v))
    return (
        "below 0.0001"
        if d < Decimal("0.0001")
        else N.show(N.number(d), decimals=4).rstrip("0").rstrip(".")
    )


def _night_tests(rv: Any) -> int | None:
    doc = getattr(rv, "doc", None)
    return figures.tests_run(doc) if isinstance(doc, dict) else None


def weighed_with(tests: Any, night: int | None) -> str:
    """The tests a finding was corrected with, named against Sweep's count of the night (0.47.2,
    ABG 4 Dec: "all 857 tests of the night" beside Sweep's 861). The finding's group leaves out
    goal checks and other groups' tests (outside numbers), so "all" only when the two agree."""
    if night is None or int(night) == int(tests):
        return f"all {N.count(tests)} tests of the night"
    return f"across the {N.count(tests)} tests weighed with it, of the night’s {N.count(night)}"


def gates(rv: RunView, f: dict[str, Any], result: dict[str, Any] | None) -> list[dict[str, str]]:
    """The gates the finding passed (detect._gate's order), each with its value against its
    threshold: the detector's own (net hiding gross's offset ratio) or the raw signal, the floor,
    the false-discovery correction across the night's tests, no known pattern (M15.3)."""
    from othor.engine.detect import RAW_P

    spec = rv.compiled
    params = (result or {}).get("params", {})
    out: list[dict[str, str]] = []
    if (
        f["detector"] == "net_hiding_gross"
        and result is not None
        and result.get("statistic") is not None
    ):
        need = Decimal(str(params.get("offset_ratio", "3")))
        out.append(
            {
                "name": "The parts offset each other",
                "why": "Moves up and down, against the net change · needs "
                f"{N.count(need)}× or more",
                "value": f"{N.number(Decimal(str(result['statistic']))):.1}×",
            }
        )
    elif f.get("p_value") is not None or (result or {}).get("p_value") is not None:
        p = f.get("p_value") or (result or {}).get("p_value")
        out.append(
            {
                "name": "It stands out",
                "why": f"How unusual it is on its own · needs p under {_small(RAW_P)}",
                "value": f"p {_small(p)}",
            }
        )
    floor = Decimal(str(spec.get("detectors", {}).get("materiality_inr", "500000")))
    if f.get("money"):
        out.append(
            {
                "name": "It is material",
                "why": f"{_basis(f.get('money_basis', ''), spec)} · your floor is "
                f"{sweep_text.money(floor)}",
                "value": sweep_text.money(f["money"]),
            }
        )
    if f.get("q_value") is not None:
        fdr = Decimal(str(params.get("fdr_q", spec.get("detectors", {}).get("fdr_q", "0.01"))))
        tests = figures.tests_weighed(params)
        keep = params.get("keep_q")  # #142: the looser bar an open finding stays open under
        out.append(
            {
                "name": "It isn’t chance",
                "why": (
                    "After correcting " + weighed_with(tests, _night_tests(rv))
                    if tests
                    else "After correcting the night’s tests"
                )
                + f" · needs under {_small(fdr)}"
                + (f" to open, under {_small(keep)} to stay open" if keep else ""),
                "value": f"q {_small(f['q_value'])}",
            }
        )
    n = len(spec.get("suppressions", []) or [])
    out.append(
        {
            "name": "No known pattern explains it",
            "why": f"Checked against your {N.count(n)} known pattern{'s' if n != 1 else ''}",
            "value": "None match",
        }
    )
    return out


def moved(rv: RunView, f: dict[str, Any]) -> dict[str, Any] | None:
    """Net hiding gross's "How the total moved" (M15.3): the previous total, each part's move,
    this total, as a waterfall ChartSpec built from the stored contributions and the run's series;
    an "Other" part when the breakdown doesn't add up to the total; the numbers it used."""
    from othor.charts.spec import Axis, Category, ChartSpec
    from othor.engine.finding_charts import fold_below, money_unit

    sl = f.get("slots") or {}
    if f["detector"] != "net_hiding_gross" or not sl.get("contributions"):
        return None
    series = series_of(rv)
    metric, b = f["metric"], f.get("breakdown") or ""
    prev_p, now_p = sl["previous"], sl["period"]
    contrib = {k: Decimal(str(v)) for k, v in sl["contributions"].items()}
    parts = series.values_of(metric, "month", b)
    level = {
        (s.breakdown_value or ""): {
            p.isoformat(): Decimal(str(v))
            for p, v in zip(s.periods, s.values, strict=True)
            if v == v
        }
        for s in parts
    }
    total = series.get(metric, "month")
    tot = (
        {
            p.isoformat(): Decimal(str(v))
            for p, v in zip(total.periods, total.values, strict=True)
            if v == v
        }
        if total is not None
        else {}
    )
    before = tot.get(
        prev_p, sum((level.get(k, {}).get(prev_p, Decimal(0)) for k in contrib), Decimal(0))
    )
    after = tot.get(
        now_p, sum((level.get(k, {}).get(now_p, Decimal(0)) for k in contrib), Decimal(0))
    )
    order = sorted(contrib, key=lambda k: (-contrib[k], k))
    # parts that moved under a fifth of the floor (₹1 L of ₹5 L) fold into "Other", with whatever
    # the breakdown doesn't cover (M15.6: the floor is the owner's, in their currency)
    fold = fold_below(rv.compiled)
    shown = [k for k in order if abs(contrib[k]) >= fold]
    other = after - before - sum(contrib[k] for k in shown)
    unit, div = money_unit()  # ₹ crore or $ millions (M15.6)
    cr = Decimal(str(div))
    pm, nm = (dt.date.fromisoformat(x).strftime("%b") for x in (prev_p, now_p))
    cats = [Category(f"{pm} total", float(round(before / cr, 2)), "neutral", total=True)]
    cats += [
        Category(
            k or "—", float(round(contrib[k] / cr, 2)), "negative" if contrib[k] < 0 else "positive"
        )
        for k in shown
    ]
    if abs(other) >= fold:
        cats.append(Category("Other", float(round(other / cr, 2)), "muted"))
    cats.append(Category(f"{nm} total", float(round(after / cr, 2)), "neutral", total=True))
    # each bar labelled as the words say it (the finding panel review, owner 7 Dec 2026)
    exact = [before, *(contrib[k] for k in shown)]
    exact += [other] if abs(other) >= fold else []
    cats = [
        dataclasses.replace(c, label=sweep_text.money(v) if c.total else values.change("inr", v))
        for c, v in zip(cats, [*exact, after], strict=True)
    ]
    name = str(rv.compiled.get("metrics", {}).get(metric, {}).get("name") or metric)
    spec = ChartSpec(
        id=f"test:{f['fingerprint']}",
        kind="waterfall",
        title=f"How the total moved · {name} by {b}, {pm} → {nm} {now_p[:4]}",
        unit=unit,
        x=Axis("category"),
        categories=tuple(cats),
        alt_text=f"{name}: {pm} total {sweep_text.money(before)}, "
        + ", ".join(
            f"{c.key or '—'} {values.change('inr', contrib[c.key])}"
            for c in cats[1:-1]
            if c.key in contrib
        )
        + f", {nm} total {sweep_text.money(after)}.",
        provenance={"finding": f["fingerprint"], "metric_id": metric},
    )
    net, gross = after - before, sum(abs(v) for v in contrib.values())
    rise = [k for k in order if contrib[k] > 0][:1]
    fall = [k for k in reversed(order) if contrib[k] < 0][:1]
    said = ", ".join(
        [f"{k} up {sweep_text.money(contrib[k])}" for k in rise]
        + [f"{k} down {sweep_text.money(-contrib[k])}" for k in fall]
    )
    line = (
        f"The total {'fell' if net < 0 else 'rose'} {sweep_text.money(abs(net))}. Underneath, "
        f"{sweep_text.money(gross)} moved: {said}."
    )
    keys = order
    prev_col = sweep_text.money_col(
        [level.get(k, {}).get(prev_p, Decimal(0)) for k in keys] + [before]
    )
    now_col = sweep_text.money_col(
        [level.get(k, {}).get(now_p, Decimal(0)) for k in keys] + [after]
    )
    # the change column in one unit too, a part that didn't move '₹0' (the finding panel review,
    # owner 7 Dec 2026: never '+₹0.23' in rupees beside '−₹1.4 Cr')
    ch_col = sweep_text.change_col([contrib[k] for k in keys] + [net])
    rows = [[k or "—", prev_col[i], now_col[i], ch_col[i]] for i, k in enumerate(keys)]
    rows.append(["Total", prev_col[-1], now_col[-1], ch_col[-1]])
    stake = None
    fl = (sl.get("fall") or {}).get("name")
    if fl is not None and fl in level:
        a, z = level[fl].get(prev_p), level[fl].get(now_p)
        if a is not None and z is not None:
            stake = f"= {fl}’s fall, {pm} {sweep_text.money(a)} − {nm} {sweep_text.money(z)}."
    return {
        "chart": spec,
        "line": line,
        "headers": [b.capitalize() or "Part", pm, nm, "Change"],
        "rows": rows,
        "stake": stake,
        "breakdown": f"{b.capitalize()} · {N.count(len(contrib))} values" if b else None,
        "window": f"{pm} {prev_p[:4]} → {nm} {now_p[:4]}, complete months",
    }


HISTORY_NIGHTS = 30


def history(
    s: Session, f: dict[str, Any], upto: Run | None = None
) -> tuple[list[dict[str, Any]], str]:
    """A finding's dated History (board 4g, M15.3): the nights it was found, from what the runs
    already store (its row in each run, the briefs that carried it, the owner's holds), newest
    first, and a line for what came after the run shown. No engine change: nights its test ran
    without passing aren't stored per finding.

    One row per night (0.47.1, ABG run #0329; the finding panel review, owner 7 Dec 2026): a date
    run again keeps its latest run only, as the brief does, and the briefs that carried it that
    night join its row ("Open · day 4 · ₹1.4 Cr · in the Leadership brief"); "Resolved" carries no
    money. A panel opened on an older run (`upto`) stops at that night, and says in one line when
    the finding was resolved after it ("Resolved on 2 Nov"), never listing later nights."""
    from othor.briefs.models import Brief, BriefIssue
    from othor.engine.models import Mute, Snooze

    fp = f["fingerprint"]
    q = (
        sa.select(Finding, Run.number, Run.run_date)
        .join(Run, Run.id == Finding.run_id)
        .where(Finding.fingerprint == fp)
        .order_by(Run.number.desc())
        .limit(HISTORY_NIGHTS * 4)
    )
    every = s.execute(q).all()
    later = ""
    if upto is not None:
        # by night, not run number: a date run again later has a higher number but the same night
        def after(g: Any) -> bool:
            return g[2] > upto.run_date or (g[2] == upto.run_date and g[1] > upto.number)

        gone = [g for g in every if after(g) and g[0].status == "resolved"]
        if gone:
            later = f"Resolved on {fmt.day_month(min(g[2] for g in gone))}"
        every = [g for g in every if not after(g)]
    nights: set[dt.date] = set()
    found = []
    for got in every:  # newest run first: the first of each date is that night's latest run
        if got[2] in nights:
            continue
        nights.add(got[2])
        found.append(got)
    found = found[:HISTORY_NIGHTS]
    # resolved once is enough: the nights after it that still carry it resolved add nothing
    # (the finding panel review, owner 7 Dec 2026: never "Resolved" three nights running)
    found = [
        g
        for i, g in enumerate(found)
        if not (
            g[0].status == "resolved"
            and i + 1 < len(found)
            and found[i + 1][0].status == "resolved"
        )
    ]
    rows: list[dict[str, Any]] = []
    by_run: dict[Any, dict[str, Any]] = {}
    for row, number, day in found:
        # the money as the finding's header says it (#168, 0.41): "₹1.5 L / month" for a broken
        # relationship, "₹92.8 L at risk" for a spread, not the year's total beside a month
        money = (
            sweep_text.money_tag({**(row.body or {}), "detector": row.detector, "money": row.money})
            if row.money and row.status != "resolved"
            else ""
        )
        if row.status == "resolved":
            what = "Resolved"
        elif row.change == "New":
            what = "Found"
        elif row.change in ("Worse", "Better"):
            what = row.change
        else:
            what = row.change or "Open"
        r = {"on": day, "run": number, "what": what + (f" · {money}" if money else ""), "order": 1}
        by_run[row.run_id] = r
        rows.append(r)
    if by_run:
        issues = s.execute(
            sa.select(BriefIssue, Brief.name)
            .join(Brief, Brief.id == BriefIssue.brief_id)
            .where(BriefIssue.run_id.in_(list(by_run)))
            .order_by(Brief.name)
        ).all()
        seen: set[tuple[Any, str]] = set()
        for issue, name in issues:
            if any(i.get("fingerprint") == fp for i in issue.body.get("items") or []):
                key = (issue.run_id, name)
                if key in seen:
                    continue
                seen.add(key)
                label = name if name.lower().endswith("brief") else f"{name} brief"
                by_run[issue.run_id]["what"] += f" · in the {label}"
    until = upto.run_date if upto is not None else None
    for sn in s.scalars(sa.select(Snooze).where(Snooze.fingerprint == fp, holds.seen(Snooze))):
        rows.append(
            {
                "on": fmt.local(sn.created_at).date(),
                "run": None,
                "what": f"Snoozed until {fmt.day_month(sn.until)}",
                "order": 0,
            }
        )
        if sn.ended_at:
            rows.append(
                {
                    "on": fmt.local(sn.ended_at).date(),
                    "run": None,
                    "what": "Snooze undone",
                    "order": 0,
                }
            )
    for mu in s.scalars(sa.select(Mute).where(Mute.fingerprint == fp, holds.seen(Mute))):
        rows.append(
            {"on": fmt.local(mu.created_at).date(), "run": None, "what": "Muted", "order": 0}
        )
        if mu.ended_at:
            rows.append(
                {"on": fmt.local(mu.ended_at).date(), "run": None, "what": "Unmuted", "order": 0}
            )
    if until is not None:  # an older run's panel: nothing after its night
        rows = [r for r in rows if r["run"] is not None or r["on"] <= until]
    rows.sort(key=lambda r: (r["on"], -(r["run"] or 0), r["order"]), reverse=True)
    return rows, later


STATE_NOTE = {
    "measured": "Measured: a computed gap, no claim about why.",
    "needs_confirmation": "Needs confirmation: two systems disagree; check the source before "
    "acting.",
    "not_determinable": "Not determinable: the gap is measured; why it happened can’t be told "
    "from the data.",
}


def at_risk_setting(params: dict[str, Any], spec: dict[str, Any]) -> tuple[str, str] | None:
    """#138: how a change in a number with no ₹ of its own priced its linked ₹ (the linked ₹,
    the share of it at risk and how that share was read, the cap), from the result's parameters;
    None for any other money (and for a run sealed before #138)."""
    if params.get("at_risk_too_small"):  # #539
        return ("Money at risk", "None: the change is too small to put money on")
    if params.get("linked_money") is None:
        return None
    from othor.engine.detectors.common import share_text

    key = str(params["linked_metric"])
    linked = str(spec.get("metrics", {}).get(key, {}).get("name") or key)
    of = f"{linked} ({sweep_text.money(params['linked_money'])} since the change)"
    if params.get("at_risk_scaling") == "from_zero":
        return ("Money at risk", f"Can't be sized: the number started from 0 · linked to {of}")
    said = str(params.get("at_risk_direction") or "")
    if params.get("good_when") and params.get("at_risk_fraction_used") is None:
        # 0.40: read by the number's good direction (its goal's, or its own setting)
        why = (
            "it came back inside its range"
            if said.startswith("good: back")
            else "it moved the way its goal wants"
            if said.startswith("good") and params.get("good_when_from") == "goal"
            else "it moved the way its good direction wants"
            if said.startswith("good")
            else "it stayed inside its range"
            if said.startswith("inside")
            else "it is a number to just watch"
        )
        return ("Money at risk", f"None: {why} · linked to {of}")
    if params.get("at_risk_fraction_used") is None:  # a move the way its goal wants
        return ("Money at risk", f"None: it moved the way its goal wants · linked to {of}")
    share = params.get("at_risk_scaling") == "share"
    how = {  # what the share was read from (#158: a spread's extra, a stock's distance out)
        "spread": "the extra spread in points of the whole"
        if share
        else "the extra spread as a share of the usual level",
        "outside_usual_range": "how far it went outside its usual range, in points of the whole"
        if share
        else "how far it went outside its usual range, as a share of where it was",
        # 0.40: only the part outside the owner's range
        "outside_its_range": "only the part outside your range, in points of the whole"
        if share
        else "only the part outside your range, as a share of the edge it crossed",
    }.get(
        str(params.get("at_risk_measure")),
        "the move in points of the whole" if share else "the move as a share of where it was",
    )
    return (
        "Money at risk",
        f"{share_text(float(params['at_risk_fraction_used']))} of {of}: {how}, "
        f"never more than {share_text(float(params['at_risk_cap']))}",
    )


def test_tab(rv: RunView, s: Session | None, f: dict[str, Any]) -> dict[str, Any]:
    """The finding panel's Test tab, "How is this calculated?" (M15.3, the v0.15 design): what it
    tested, how it moved, the gates it passed with their values, the money and its arithmetic,
    the numbers it used, method and settings, and whether the run replays."""
    spec = rv.compiled
    det = REGISTRY.get(f["detector"])
    result = _result(rv, f)
    params = (result or {}).get("params", {})
    start, end = (dt.date.fromisoformat(x) for x in f["window"])
    floor = Decimal(str(spec.get("detectors", {}).get("materiality_inr", "500000")))
    name = str(spec.get("metrics", {}).get(f["metric"], {}).get("name") or f["metric"])
    sl = f.get("slots") or {}
    period = dt.date.fromisoformat(sl["period"]).strftime("%B") if sl.get("period") else ""
    tested = sweep_text.TESTED.get(f["detector"], "").format(
        metric=lower_first(name),
        breakdown=(f.get("breakdown") or "part"),
        period=period,
    )
    mv = moved(rv, f)
    g = gates(rv, f, result)
    fdr = Decimal(str(params.get("fdr_q", spec.get("detectors", {}).get("fdr_q", "0.01"))))
    settings: list[tuple[str, str]] = [
        ("Method", METHOD.get(f["detector"], "")),
        (
            "Window",
            mv["window"] if mv else f"{fmt.day_month(start)} – {fmt.day_month(end)} {end.year}",
        ),
    ]
    if mv and mv["breakdown"]:
        settings.append(("Breakdown", mv["breakdown"]))
    if f["detector"] == "net_hiding_gross" and params.get("offset_ratio"):
        settings.append(
            (
                "Offset needed",
                f"{N.count(Decimal(str(params['offset_ratio'])))}× the net change",
            )
        )
    at_risk = at_risk_setting(params, spec)
    if at_risk is not None:
        settings.append(at_risk)
    settings += [
        ("Materiality floor", f"{sweep_text.money(floor)} · company setting"),
        (
            "False discoveries",
            f"{N.percent(fdr)} (Benjamini–Hochberg), "
            + (
                weighed_with(figures.tests_weighed(params), _night_tests(rv)).replace(
                    "all ", "across all ", 1
                )
                if figures.tests_weighed(params)
                else "across every test of the night"
            ),
        ),
        *(
            [
                (
                    "Stays open",
                    f"while q is under {_small(params['keep_q'])}, once open"
                    + (" · kept open tonight" if params.get("kept_open") else ""),
                )
            ]
            if params.get("keep_q")
            else []
        ),
        (
            "Run",
            f"#{rv.run.number:04d} · {fmt.date_short(rv.run.run_date)} · "
            f"Business Model v{rv.spec.ontology_version} · "
            f"{sweep_text.LABELS.get(f['detector'], f['detector'])} v"
            f"{f.get('version') or (det.version if det else '')}",
        ),
    ]
    rep = last_replay(s, rv.run.id) if s is not None else None
    also = sl.get("also_by") or []
    evidence = f.get("evidence") or []
    headers = sorted({k for e in evidence for k in e if not isinstance(e[k], dict | list)})[:6]
    return {
        "tested": tested,
        "moved": mv,
        "chart": mv["chart"] if mv else chart_of(f),
        "gates": g,
        "gates_title": f"{N.count(len(g))} gate{'s' if len(g) != 1 else ''}, all passed",
        "money": sweep_text.money(f["money"]) if f.get("money") else None,
        "stake": (mv or {}).get("stake")
        or (_basis(f.get("money_basis", ""), spec) + "." if f.get("money_basis") else None),
        "state_note": STATE_NOTE.get(f["state"])
        or (
            "Assessed: the evidence passes every gate; confidence "
            + (f.get("confidence") or "").lower()
            + "."
            if f["state"] == "assessed"
            else ""
        ),
        "settings": settings,
        "replays": bool(rep and rep.get("ok")),
        "state": f["state"],
        "confidence": f.get("confidence"),
        "reconstructed": f.get("reconstructed_only"),
        # in the number's own unit by the one formatter (0.48), never ₹ whatever the unit
        "allocated": values.text(_metric_unit(spec, f) or "inr", sl["allocated"])
        if sl.get("allocated")
        else None,
        "also": [sweep_text.LABELS.get(a, a) for a in also],
        "support": supporting(rv, f),
        "evidence": None
        if mv or not evidence
        else {
            "headers": headers,
            "rows": [
                [_cell(e.get(h), h, _metric_unit(spec, f)) for h in headers] for e in evidence[:50]
            ],
        },
    }


MONEY_KEYS = {"change", "value", "last_12m", "money", "amount"}
VALUE_KEYS = MONEY_KEYS | {"a", "b", "difference", "before", "after", "actual", "expected"}


def _metric_unit(spec: dict[str, Any], f: dict[str, Any]) -> str | None:
    """The unit of the number a finding is on (None when the spec doesn't name one)."""
    u = (f.get("slots") or {}).get("unit")
    return u or ((spec.get("metrics") or {}).get(f.get("metric")) or {}).get("unit")


def _cell(v: Any, key: str = "", unit: str | None = None) -> str:
    """An evidence cell: a date as a day, a figure of the finding's number in its unit by the one
    formatter (0.48: a count of 1,20,000 was written '₹1.2 L'); money where the number is money
    or names no unit."""
    if v is None:
        return ""
    s = str(v)
    try:
        dt.date.fromisoformat(s)
        return fmt.day_month(dt.date.fromisoformat(s))
    except ValueError:
        pass
    try:
        d = Decimal(s)
    except ArithmeticError:  # not a number (decimal.InvalidOperation)
        return s
    if key == "share" and abs(d) <= 1:
        return values.share_fine("percent", d)
    if unit and unit != "inr":
        if key in VALUE_KEYS:
            return values.text(unit, d)
        return N.show(
            N.number(d), decimals=2 if d % 1 else 0
        )  # a count of rows or days, not the number
    if key in MONEY_KEYS or abs(d) >= fmt.LAKH:
        return values.text("inr", d)
    return N.show(N.number(d), decimals=2 if d % 1 else 0)


def _components(spec: dict[str, Any], key: str, seen: set[str] | None = None) -> list[str]:
    seen = seen or set()
    if key in seen:
        return []
    seen.add(key)
    out = [key]
    for c in spec["metrics"].get(key, {}).get("components") or []:
        out += _components(spec, c, seen)
    return out


def rules_for(spec: dict[str, Any], metric: str) -> list[dict[str, str]]:
    """The rules a number follows in a compiled spec (its own and its parts'), one per text."""
    parts = set(_components(spec, metric))
    rules: list[dict[str, str]] = []
    for r in spec.get("rules", []):
        row = {"text": r["text"] or r["key"], "kind": r["kind"].replace("_", " ")}
        # one rule per text: a join written once per part metric reads once (4f1, M12b)
        if parts & set(r.get("applies_to") or []) and row not in rules:
            rules.append(row)
    return rules


def kind_words(m: dict[str, Any]) -> str:
    """The number panel's "Kind" (#307): a share in % is neither a total nor a value as of a
    day, so a share or a ratio says so."""
    flow = m.get("kind") == "flow"
    if m.get("unit") == "percent":
        return "a share, per period" if flow else "a share as of each day"
    if m.get("unit") == "ratio":
        return "a ratio, per period" if flow else "a ratio as of each day"
    return "a total per period" if flow else "a value as of each day"


def _named(text: str, names: dict[str, str]) -> str:
    """A rule's words with every source key, as a whole word, in the page's words for it."""
    out = str(text or "")
    for key in sorted(names, key=len, reverse=True):
        if key and names[key] and key != names[key]:
            out = re.sub(rf"(?<![\w]){re.escape(key)}(?![\w])", names[key], out)
    return out


def metric_tab(rv: RunView, s: Session, f: dict[str, Any]) -> dict[str, Any]:
    from othor.connectors import naming

    spec = rv.compiled
    m = spec["metrics"].get(f["metric"], {})
    # a rule's words name each source as the page does ("in the ERP", never "in erp_db"; the
    # finding panel review, owner 7 Dec 2026); the compiled spec is untouched
    names = naming.spoken_names(s, rv.run.company_id)
    rules = [{**r, "text": _named(r["text"], names)} for r in rules_for(spec, f["metric"])]
    unit = {
        "inr": fmt.currency_symbol(),
        "count": "count",
        "days": "days",
        "hours": "hours",
        "percent": "%",
        "ratio": "ratio",
        "metres": "metres",
    }
    defs = [
        ("Kind", kind_words(m)),
        ("Grain", str(m.get("grain") or "")),
        (
            "Breakdowns",
            " · ".join(
                spec.get("breakdowns", {}).get(b, {}).get("name", b)
                for b in m.get("breakdowns") or []
            ),
        ),
        ("Unit", unit.get(str(m.get("unit")), str(m.get("unit") or ""))),
    ]
    if m.get("components"):
        defs.insert(
            0,
            (
                "Built from",
                ", ".join(spec["metrics"].get(c, {}).get("name", c) for c in m["components"]),
            ),
        )
    source = [("Where it runs", str(m.get("run_location") or m.get("source_label") or ""))]
    srcs = m.get("sources") or []
    if srcs:
        source.insert(0, ("Book of record", ", ".join(srcs)))
    used = sorted(
        {
            sweep_text.LABELS.get(r["detector"], r["detector"])
            for r in rv.results
            if r.get("metric") == f["metric"]
        }
    )
    return {
        "name": m.get("name") or f["metric"],
        "description": m.get("description") or "",
        "definition": defs,
        "source": source,
        "rules": rules,
        "version": [
            (
                "Spec",
                f"v{rv.spec.ontology_version} · "
                f"compiled {fmt.day_month(rv.spec.created_at.date())}",
            ),
            ("Definition", str(m.get("definition_hash") or "")[:12]),
            (
                "Used in",
                f"{N.count(len(used))} detectors" + (f" · {', '.join(used)}" if used else ""),
            ),
        ],
    }


def _series_key(f: dict[str, Any]) -> tuple[str, str, str]:
    first = (f.get("series") or [f"{f['metric']}|month||"])[0]
    metric, grain, bd = ([*first.split("|"), "", "", ""])[:3]
    return metric, grain, bd


def _query_key(q: dict[str, Any], grain: str, bd: str, total: bool = True) -> str | None:
    """The spec's statement behind one stored series. The compiler keys a metric's statements
    `grain:breakdown` (the total is `week:`, with the colon); a snapshot has one grain, `as_of`,
    whatever grain its series is read at; a series the run builds from the daily statement (a
    week of days) falls back to `day:`; and (`total`, the series' own metric only) a breakdown
    the metric can't be queried by (a share's) to its total. #323: the total's key was looked
    up without its colon, and `as_of` not at all, so most findings showed no statement."""
    for b in (bd, "") if bd and total else (bd,):
        for g in (grain, "day", "as_of"):
            for key in (f"{g}:{b}", *((g,) if not b else ())):  # bare grain: as looked up before
                if key in q:
                    return key
    return None


def _series_keys(f: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Every metric series the finding read (a relationship reads two), in order, once each."""
    out: list[tuple[str, str, str]] = []
    for first in f.get("series") or [f"{f['metric']}|month||"]:
        metric, grain, bd = ([*str(first).split("|"), "", "", ""])[:3]
        if (metric, grain, bd) not in out:
            out.append((metric, grain, bd))
    return out


def sql_tab(rv: RunView, s: Session, f: dict[str, Any]) -> dict[str, Any]:
    """The statements the run executed for this finding's metric (and, for a derived metric,
    its parts), as `run_query` holds them, with where they ran."""
    spec = rv.compiled
    metric, grain, bd = _series_key(f)
    statements: list[tuple[str, str, str]] = []
    keys = _series_keys(f)
    if f.get("metric") and all(k[0] != f["metric"] for k in keys):
        keys.append((str(f["metric"]), grain, bd))  # its own metric, if no series names it
    for name, g, b in keys:
        for part in _components(spec, name):
            q = spec["metrics"].get(part, {}).get("queries") or {}
            key = _query_key(q, g, b, total=part == name)
            if key is not None and (part, key, q[key]) not in statements:
                statements.append((part, key, q[key]))
    fam = str(f.get("family") or "")
    probes = spec.get("probes") or {}
    if fam.startswith("reconcile:"):
        key = fam.split(":", 1)[1]
        for r in probes.get("reconcile", []):
            if r["key"] == key and r.get("kind") == "keys":
                statements += [
                    (r["left"]["label"], "reconcile", r["left"]["sql"]),
                    (r["right"]["label"], "reconcile", r["right"]["sql"]),
                ]
    if fam.startswith("entity:"):
        e = probes.get("entities", {}).get(fam.split(":", 1)[1])
        if e:
            statements.append((f"customers in {e['source']}", "entity", e["sql"]))
    if f["detector"] in ("process_artefact", "bimodal_average"):
        for r in [*probes.get("thresholds", []), *probes.get("distributions", [])]:
            if r.get("metric") == metric or r.get("key") == metric:
                statements.append((r.get("label") or metric, "probe", r["sql"]))
    # M15.1: only this finding's statements, by hash (sha256 of the SQL, as the query log keeps
    # it), not every statement of the run
    digests = {sql: hashlib.sha256(sql.encode()).hexdigest() for _p, _k, sql in statements}
    sent = (
        list(
            s.scalars(
                sa.select(RunQuery).where(
                    RunQuery.run_id == rv.run.id, RunQuery.hash.in_(set(digests.values()))
                )
            )
        )
        if digests
        else []
    )
    ids = {x.source_id for x in sent}
    names = (
        {x.id: x.name for x in s.scalars(sa.select(Source).where(Source.id.in_(ids)))}
        if ids
        else {}
    )
    out = []
    for part, key, sql in statements:
        hits = [x for x in sent if x.hash == digests[sql]]
        derived = spec["metrics"].get(part, {}).get("type") == "derived"
        out.append(
            {
                "metric": spec["metrics"].get(part, {}).get("name") or part,
                "key": key,
                # where it came from, as a comment the SQL keeps when copied (4f2, as on 6a2)
                "sql": f"-- {spec['metrics'].get(part, {}).get('name') or part} · {key} · "
                f"spec v{rv.spec.ontology_version}\n" + (hits[0].sql if hits else sql),
                "ran": bool(hits),
                "where": names.get(hits[0].source_id, "") if hits else (STORE if derived else ""),
                "rows": sum(x.rows for x in hits),
                "ms": sum(x.duration_ms for x in hits),
                "times": len(hits),
                "params": hits[0].params if hits else {},
                # the finding panel review (7 Dec 2026): the values :from and :to ran with
                "values": param_text(hits[0].params if hits else {}),
            }
        )
    return {
        "statements": out,
        "download": f"/sweep/finding/{f['fingerprint']}/result.csv?run={rv.run.number}",
    }


def param_text(params: Any) -> str:
    """A statement's parameter values as the run log keeps them, in words: ":from 1 Sep 2026 ·
    :to 4 Nov 2026" (a date in the company's day format, anything else as it is)."""
    if not isinstance(params, dict) or not params:
        return ""
    out = []
    for k in sorted(params):
        v = params[k]
        try:
            day = dt.date.fromisoformat(str(v)[:10]) if len(str(v)) >= 10 else None
        except ValueError:
            day = None
        out.append(f":{k} {fmt.day_month_year(day)}" if day else f":{k} {v}")
    return " · ".join(out)


def result_csv(rv: RunView, f: dict[str, Any]) -> str:
    """The run's stored values for the finding's series (aggregates, never source rows)."""
    metric, grain, bd = _series_key(f)
    from othor.core import csvsafe
    from othor.web import run_cache

    mine = run_cache.by_metric(rv.files.series).get(metric, ())
    # quoted, and no formulas into a spreadsheet: a breakdown value is a name (VAPT L1)
    return csvsafe.rows(
        ["period", "breakdown_value", "value", "reconstructed"],
        (
            [
                p.period.isoformat(),
                p.breakdown_value or "",
                "" if p.value is None else p.value,
                str(p.reconstructed).lower(),
            ]
            for p in sorted(mine, key=lambda p: p.sort_key())
            if p.metric == metric and p.grain == grain and p.breakdown == bd and p.complete
        ),
    )


def _phases(s: Session, run: Run) -> list[Any]:
    from othor.web.run_view import phases

    return phases(s, run)


def run_tab(rv: RunView, s: Session) -> dict[str, Any]:
    r = rv.run
    steps = list(
        s.scalars(sa.select(RunStep).where(RunStep.run_id == r.id).order_by(RunStep.ordinal))
    )
    sent = list(s.scalars(sa.select(RunQuery).where(RunQuery.run_id == r.id)))
    sources = {x.id: x for x in s.scalars(sa.select(Source))}
    manifest = read_json(rv.files.manifest) or {}
    read_rows = []
    for name, meta in sorted((manifest.get("sources") or {}).items()):
        src = next((x for x in sources.values() if x.name == name), None)
        mine = [q for q in sent if src is not None and q.source_id == src.id]
        read_rows.append(
            {
                "name": name,
                "status": meta.get("status", ""),
                "last_good": meta.get("last_good"),
                "queries": len(mine),
                "rows": sum(q.rows for q in mine),
                "kind": src.kind if src else "",
            }
        )
    took = (r.ended_at - r.started_at).total_seconds() if r.ended_at else None
    return {
        "number": f"#{r.number:04d}",
        "facts": [
            ("Run id", f"{str(r.id)[:8]}…{str(r.id)[-4:]}"),
            (
                "Run date",
                f"{fmt.day_month(r.run_date)} {r.run_date.year} · "
                f"data to {fmt.day_month(r.run_date - dt.timedelta(days=1))}",
            ),
            ("Took", f"{N.number(took):.1} s" if took is not None else ""),
            ("Spec", f"v{rv.spec.ontology_version} · {rv.spec.hash[:12]}"),
            ("Image", str(r.image_version)),
            (
                "Input hash",
                f"{(r.input_hash or '')[:12]} · {N.count(len(read_rows))} sources",
            ),
            ("Run hash", (r.run_hash or "")[:12]),
        ],
        "sources": read_rows,
        "steps": [
            {
                "name": st.name,
                "status": st.status,
                "secs": (st.ended_at - st.started_at).total_seconds()
                if st.ended_at and st.started_at
                else None,
            }
            for st in steps
        ],
        "phases": _phases(s, r),
        "replay": last_replay(s, r.id),
        "log": f"/sweep/run/{r.number}/log.json",
    }


def last_replay(s: Session, run_id: uuid.UUID) -> dict[str, Any] | None:
    # asked up to three times for one run in one panel (its foot, its chip, the run line): read
    # once per session (the finding panel review, item 20)
    memo = s.info.setdefault("last_replay", {})
    if run_id not in memo:
        memo[run_id] = _last_replay(s, run_id)
    return memo[run_id]


def _last_replay(s: Session, run_id: uuid.UUID) -> dict[str, Any] | None:
    ev = s.scalars(
        sa.select(Event)
        .where(Event.action == "run.replayed", Event.object_id == str(run_id))
        .order_by(Event.created_at.desc())
    ).first()
    return dict(ev.after or {}, at=ev.created_at) if ev else None


def footer(rv: RunView, s: Session) -> str:
    r = rv.run
    parts = [
        f"Run #{r.number:04d}",
        f"{(r.run_hash or '')[:4]}…{(r.run_hash or '')[-2:]}",
        f"spec v{rv.spec.ontology_version}",
    ]
    rep = last_replay(s, r.id)
    if rep is not None:
        parts.append("replay identical" if rep.get("ok") else "replay differs")
    else:
        parts.append("replayable")  # as the brief's footer says (4g, M12b)
    return " · ".join(parts)


def ask_for(rv: RunView, f: dict[str, Any]) -> dict[str, Any] | None:
    """The question to ask about this finding, from the same rule the brief uses (0.33: the panel
    asked Leela "What changed for South customers in October?" while the Leadership brief asked
    Priya about Tessora EU and Ravira Exports). Shaped as the finding's own question."""
    from othor.briefs.title import ask_today

    own = (f.get("text") or {}).get("question")
    got = ask_today([f], rv.compiled.get("owners") or [], rv.compiled)
    if not got or not got.get("text"):
        return own
    to = [{"name": got["to"], "role": got.get("role", "")}] if got.get("to") else []
    if not to and own:
        to = own.get("to") or []
    return {**(own or {}), "text": got["text"], "to": to}


def watching_text(s: Session, f: dict[str, Any]) -> str:
    """ "alert above 8 · Priya Menon" when an active watch covers this finding (0.33). Uses
    `watches.covering` / `watches.label` (built with the brief side of 0.33)."""
    w = watches.covering(s, f)
    return watches.label(w) if w is not None else ""


def run_word(rv: RunView, s: Session) -> str:
    """The run line's word: empty while the run replays as it should (the app never states its own
    rules in visible copy, owner 6 Dec 2026; the (i) holds the replay detail); a replay that
    differed still says so."""
    rep = last_replay(s, rv.run.id) if s is not None else None
    return "" if rep is None or rep.get("ok") else "the replay differed"


def run_detail(rv: RunView, s: Session | None = None) -> str:
    """What the run line's (i) holds (rule 5): the run, its fingerprint, the Business Model
    version, the app, and what the last replay showed."""
    r = rv.run
    h = r.run_hash or ""
    rep = last_replay(s, r.id) if s is not None else None
    replay = (
        "replayable" if rep is None else ("replay identical" if rep.get("ok") else "replay differs")
    )
    return (
        f"Run #{r.number:04d} · fingerprint {h[:4]}…{h[-2:]} · Business Model version "
        f"{rv.spec.ontology_version} · Othor AI {r.image_version} · {replay}"
    )


def run_log(rv: RunView, s: Session) -> dict[str, Any]:
    r = rv.run
    steps = s.scalars(sa.select(RunStep).where(RunStep.run_id == r.id).order_by(RunStep.ordinal))
    sent = s.scalars(sa.select(RunQuery).where(RunQuery.run_id == r.id).order_by(RunQuery.id))
    return {
        "run": {
            "number": r.number,
            "id": str(r.id),
            "kind": r.kind,
            "run_date": r.run_date.isoformat(),
            "input_hash": r.input_hash,
            "output_hash": r.output_hash,
            "run_hash": r.run_hash,
            "prev_run_hash": r.prev_run_hash,
            "spec": rv.spec.hash,
        },
        "steps": [{"name": st.name, "status": st.status, "detail": st.detail} for st in steps],
        "queries": [
            {"sql": q.sql, "params": q.params, "rows": q.rows, "ms": q.duration_ms, "hash": q.hash}
            for q in sent
        ],
    }


# --- Watch this (5d) --------------------------------------------------------------------------


@dataclass
class WatchDraft:
    fp: str
    number: str
    label: str
    indicator: dict[str, Any]
    threshold: str
    direction: str
    owner: str
    owner_note: str
    hint: str
    today: str | None
    breached: bool
    first_breach: dt.date | None
    days_ago: int | None
    chart: ChartSpec | None
    when: str
    unit: str = ""
    owners: list[str] = field(default_factory=list)
    today_text: str = ""
    # 0.33 (plan § E): the limit as the owner reads it (₹64 L, 2.4 days, 10%), the field's name
    # by direction, and the finding it was drafted from, by its title
    threshold_text: str = ""
    alert_label: str = ""
    source: str = ""

    @property
    def owner_options(self) -> list[tuple[str, str]]:
        return [(n, n) for n in self.owners] or [("", "No owner in your Business Model")]


def watch_draft(rv: RunView, f: dict[str, Any], threshold: str | None = None) -> WatchDraft | None:
    series = series_of(rv)
    spec = rv.compiled
    d = watches.draft(f, series, spec)
    if d is None:
        return None
    thr = threshold or d["threshold"]
    w = f.get("text") or {}
    who = w.get("owners") or []
    owner = who[0]["name"] if who else ""
    unit = d["unit"]
    kind = d["indicator"]["kind"]
    end = rv.run.run_date - dt.timedelta(days=1)
    rep = watches.replay(d["indicator"], series, thr, d["direction"], end)
    today = watches.indicator(d["indicator"], series, [])
    if d["indicator"]["kind"] == "finding_slot":
        today = str((f.get("slots") or {}).get(d["indicator"]["slot"]))
    breached = today is not None and (
        Decimal(today) > Decimal(thr)
        if d["direction"] == "above"
        else Decimal(today) < Decimal(thr)
    )
    first = dt.date.fromisoformat(rep["first_breach"]) if rep["first_breach"] else None
    hint = ""
    h = d["hint"]
    if h["kind"] == "halfway":
        before = fmt.day_month(dt.date.fromisoformat(h["before"]))
        hint = (
            f"Halfway between its usual high ({_unit_value(h['value'], unit, kind)}, before "
            f"{before}) and today ({_unit_value(h['today'], unit, kind)}). Change it if you want "
            "a different line."
        )
    elif h["kind"] == "never_passed":
        before = fmt.day_month(dt.date.fromisoformat(h["before"]))
        hint = f"Before {before} it never went past {_unit_value(h['value'], unit, kind)}"
    elif h["kind"] == "level_before":
        hint = f"Where it was before the step: {_unit_value(h['value'], unit, kind)}"
    elif h["kind"] == "today":
        hint = f"Today {_unit_value(h['value'], unit, kind)}"
    first_name = owner.split(" ")[0] if owner else ""
    covers = _covers(spec, f)
    briefs = (
        (
            f" and in every brief that covers {covers}"
            if covers
            else " and in the briefs that carry it"
        )
        if features.BRIEFS
        else ""
    )
    naming = f", naming {first_name}" if first_name else ""
    stays = "below" if d["direction"] == "above" else "above"
    when = f"It shows on Home{briefs}, the next morning{naming}. Nothing while it stays {stays}."
    chart = _replay_chart(f, d, rep, thr, unit)
    return WatchDraft(
        fp=f["fingerprint"],
        number="",
        label=plain_label(d["label"]),
        indicator=d["indicator"],
        threshold=thr,
        direction=d["direction"],
        owner=owner,
        owner_note=_owner_note(spec, owner, f),
        hint=hint,
        today=today,
        breached=breached,
        first_breach=first,
        days_ago=(end - first).days if first else None,
        chart=chart,
        when=when,
        unit=unit,
        owners=sorted(o["name"] for o in spec.get("owners", [])),
        today_text=_unit_value(today, unit, kind) if today is not None else "",
        threshold_text=threshold_text(thr, unit, kind),
        alert_label=f"Tell me when it goes {d['direction']}",
        source=str(w.get("title") or ""),
    )


def plain_label(label: str) -> str:
    """A watch's name in plain words (rule 10); the measure's detail stays in the provenance."""
    label = label.replace(" · p90 − p10 days, 7-day window", ", last 7 days")
    return re.sub(r" · weekly$", ", each week", label)


def _covers(spec: dict[str, Any], f: dict[str, Any]) -> str:
    """What the briefs that would carry the alert cover, by the number's name and its part
    ("overdue amount, over 90 days"); empty when the finding isn't a number's (a reconcile)."""
    m = spec.get("metrics", {}).get(f["metric"])
    if not m:
        return ""
    name = str(m.get("name") or f["metric"])
    name = lower_first(name)
    part = f.get("breakdown_value")
    return f"{name}, {part}" if part else name


def _owner_note(spec: dict[str, Any], owner: str, f: dict[str, Any] | None = None) -> str:
    """What the owner looks after, as names (the areas this finding falls in first)."""
    areas = [a for o in spec.get("owners", []) if o["name"] == owner for a in o.get("areas", [])]
    if not areas:
        return ""
    if f is not None:
        keys = {f.get("metric"), f.get("family"), f.get("breakdown_value"), f.get("detector")}
        keys |= set(f.get("entities") or [])
        keys |= {k for a in areas for k in [a] if str(f.get("metric", "")).startswith(f"{a}_")}
        mine = [a for a in areas if a in keys]
        areas = mine or areas[:3]
    names = list(dict.fromkeys(_area_name(spec, a) for a in areas))
    joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"Looks after {joined} in your Business Model"


def _area_name(spec: dict[str, Any], key: str) -> str:
    m = spec.get("metrics", {}).get(key)
    if m and m.get("name"):
        n = str(m["name"])
        return lower_first(n)
    if key and key[:1].isupper():  # a place or a customer, as written
        return key
    label = sweep_text.LABELS.get(key)
    return str(label or key.replace("_", " ")).lower()


def _unit_value(v: Any, unit: str, kind: str | None = "value") -> str:
    """A watch's figure in its number's unit, by the one formatter (`values.indicator_text`):
    '2.4 days', '₹64 L', '45%' (a level, never '+45%'), '+10%' (a change against the average),
    '95%' or '2.9×' for a ratio (never '1'), '14'."""
    from othor.briefs.values import indicator_text

    if v is None:
        return "—"
    return indicator_text(Decimal(str(v)), kind, unit or None)


def threshold_text(v: Any, unit: str, kind: str | None = "value") -> str:
    """The limit as the field shows it: ₹64 L, 2.4 days, 10%, 2.9×, 14 (never 6.4E+6); what
    `parse_threshold` reads back."""
    try:
        d = Decimal(str(v))
    except (ArithmeticError, ValueError):
        return str(v)
    if kind == "vs_average":
        return _unit_value(d, unit, kind).lstrip("+")
    return _unit_value(d, unit, kind)


def parse_threshold(text: str | None, unit: str) -> str | None:
    """The limit the owner typed, as a plain decimal: "₹64 L", "64,00,000", "6400000",
    "1.2 Cr", "$2.5M", "10%", "2.4 days" (0.33). None when it isn't a number."""
    if text is None:
        return None
    t = text.strip().lower().replace(",", "").replace("₹", "").replace("$", "").replace(" ", "")
    t = re.sub(r"(days?|d)$", "", t)
    if unit == "hours":
        t = re.sub(r"(hours?|hrs?|h)$", "", t)
    if unit == "ratio":
        t = t.removesuffix("×").removesuffix("x")  # a multiple, as the field writes it: '2.9×'
    mult = Decimal(1)
    for suffix, m in (("crore", 7), ("cr", 7), ("lakh", 5), ("l", 5), ("k", 3), ("m", 6), ("b", 9)):
        if t.endswith(suffix) and unit == "inr":
            t, mult = t[: -len(suffix)], Decimal(10) ** m
            break
    pct = t.endswith("%")
    t = t.rstrip("%").lstrip("+")
    try:
        d = Decimal(t) * mult
    except (ArithmeticError, ValueError):
        return None
    if not d.is_finite():
        return None
    if (unit == "percent" and (pct or abs(d) > 1)) or (unit == "ratio" and pct):
        d = d / 100  # a ratio typed as a share ('95%') is 0.95; '2.9×' or '2.9' is 2.9
    return str(d.normalize()) if d != d.to_integral() else str(d.quantize(Decimal(1)))


def watch_threshold(rv: RunView, f: dict[str, Any], text: str | None) -> str | None:
    """What a typed limit means for this finding's watch (its unit from the draft)."""
    d = watches.draft(f, series_of(rv), rv.compiled)
    return parse_threshold(text, d["unit"] if d else "count")


def _replay_chart(
    f: dict[str, Any], d: dict[str, Any], rep: dict[str, Any], thr: str, unit: str
) -> ChartSpec | None:
    raw = [(day, float(v)) for day, v in rep["points"]]
    if len(raw) < 7:
        return None
    u, div = _watch_unit(unit, [v for _, v in raw] + [float(thr)])
    pts = [(day, v / div) for day, v in raw]
    side = "above" if d["direction"] == "above" else "below"
    limit = _unit_value(thr, unit, d["indicator"]["kind"])
    ann = [Annotation("threshold", value=float(thr) / div, label=f"alert {side} {limit}")]
    first = dt.date.fromisoformat(rep["first_breach"]) if rep["first_breach"] else None
    if first is not None:
        ann.append(
            Annotation(
                "vline",
                at=rep["first_breach"],
                label=f"{fmt.day_month(first)} · would have alerted",
                role="negative",
                style="dashed",
            )
        )
    ends = (
        f": it would first have gone {side} on {fmt.day_month(first)}."
        if first
        else f": it never went {side}."
    )
    label = plain_label(d["label"])
    return ChartSpec(
        id=f"watch:{f['fingerprint']}",
        kind="line",
        title=f"{label} · last {N.count(len(pts))} days, against this limit",
        unit=u,
        period=Period("day", pts[0][0], pts[-1][0]),
        series=(Series("v", "Value", "neutral", tuple(pts)),),
        annotations=tuple(ann),
        provenance={"finding": f["fingerprint"]},
        alt_text=f"{label} over the last {N.count(len(pts))} days against the limit {limit}" + ends,
    )


def _watch_unit(unit: str, values_: list[float]) -> tuple[Unit, float]:
    """The chart's unit and divisor: money in crore (or $ millions) so its axis labels fit the
    gutter, lakh-sized money too (0.33: the axis showed 0,000 and raw 76,38,304)."""
    if unit == "inr":
        from othor.engine.finding_charts import money_unit

        top = max((abs(v) for v in values_), default=0.0)
        big, div = money_unit()
        return (Unit(big.type, big.code, big.scale, 2 if top / div >= 0.1 else 3), div)
    if unit == "days":
        return Unit("days", decimals=1), 1.0
    if unit == "hours":
        return Unit("hours", decimals=1), 1.0
    if unit in ("percent", "ratio"):
        if values.chart_scale(unit, values_) == values.TIMES:  # a multiple: '2.9×' (0.48)
            return Unit("times", decimals=1), 1.0
        return Unit("percent", decimals=0), 1.0
    return Unit("count"), 1.0


# --- Sweep history (0.28.1, owner 19 Nov 2026): every night since the first -----------------
# All from what each night stored: its summary (Run.summary["sweep"]), its finding rows (the
# open ones' amounts, summed by code) and the replay events. No source read, no model.


HISTORY_CHART_MIN = 7  # nights before the history chart shows


def _history_runs(s: Session) -> list[Run]:
    return list(
        s.scalars(
            sa.select(Run)
            .where(Run.kind.in_(DETECTING_KINDS), Run.status.in_(("done", "partial", "failed")))
            .order_by(Run.number.desc())
        )
    )


def run_by_number(s: Session, number: int) -> Run | None:
    """Any detecting run by its number, however old (Sweep's last-7 menu is only a shortcut)."""
    return s.scalars(
        sa.select(Run).where(
            Run.number == number,
            Run.kind.in_(DETECTING_KINDS),
            Run.status.in_(("done", "partial")),
        )
    ).first()


def _sweep_counts(r: Run) -> dict[str, Any]:
    return dict((r.summary or {}).get("sweep") or {})


def history_chart(s: Session) -> ChartSpec | None:
    """One bar per night since the first: the findings open that night."""
    runs = [r for r in reversed(_history_runs(s)) if r.status != "failed"]
    if not runs:
        return None
    days: dict[dt.date, int] = {}
    for r in runs:  # a rerun replaces the night it reran
        days[r.run_date] = int(_sweep_counts(r).get("findings") or 0)
    pts = sorted(days.items())
    if len(pts) < HISTORY_CHART_MIN:
        return None  # a few bars fill the frame and say little: the table says it until then
    busiest = max(pts, key=lambda x: (x[1], x[0]))
    alt = f"Findings open each night, {fmt.day_month(pts[0][0])} to {fmt.day_month(pts[-1][0])}"
    if busiest[1]:
        alt += f"; the most on {fmt.day_month(busiest[0])} ({N.count(busiest[1])})"
    return ChartSpec(
        id="sweep-history",
        kind="sparkline",
        title="Findings open each night",
        alt_text=alt,
        series=(
            Series(
                "open",
                "Open findings",
                "positive",
                tuple((d.isoformat(), n) for d, n in pts),
                style="bar",
            ),
        ),
    )


HISTORY_FIRST = 10  # nights shown first (owner, 19 Nov 2026: the last 10, then more in place)
HISTORY_MORE = 30  # nights each "Show older nights" adds


def history_nights(s: Session, shown: int = HISTORY_FIRST) -> dict[str, Any]:
    """The newest `shown` nights, newest first, how many older ones remain, and one line over
    every night since the first."""
    every = _history_runs(s)
    shown = max(HISTORY_FIRST, shown)
    runs = every[:shown]
    ids = [r.id for r in runs]
    money: dict[uuid.UUID, Decimal] = {}
    if ids:
        for run_id, body in s.execute(
            sa.select(Finding.run_id, Finding.body).where(
                Finding.run_id.in_(ids), Finding.status == "open"
            )
        ):
            try:
                money[run_id] = money.get(run_id, Decimal(0)) + Decimal(
                    str((body or {}).get("money") or 0)
                )
            except ArithmeticError:
                continue
    replays: dict[str, bool] = {}
    if ids:
        for ev in s.scalars(
            sa.select(Event)
            .where(Event.action == "run.replayed", Event.object_id.in_([str(i) for i in ids]))
            .order_by(Event.created_at)
        ):
            replays[ev.object_id] = bool((ev.after or {}).get("ok"))  # the latest replay wins
    rows: list[dict[str, Any]] = []
    for r in runs:
        c = _sweep_counts(r)
        done = r.status != "failed"
        rp = replays.get(str(r.id))
        total = money.get(r.id, Decimal(0))
        rows.append(
            {
                "number": r.number,
                "date": r.run_date,
                "kind": RUN_KIND.get(r.kind, ""),
                "done": done,
                "tests": figures.tests_run(c),
                "new": int(c.get("new") or 0),
                "open": int(c.get("findings") or 0),
                "resolved": int(c.get("resolved") or 0),
                "money": sweep_text.money(total) if done and total else "–",
                "replays": "Same bytes" if rp is True else "Differs" if rp is False else "–",
                "href": f"/sweep?run={r.number}" if done else None,
            }
        )
    done_all = [(r.run_date, _sweep_counts(r)) for r in every if r.status != "failed"]
    line = ""
    if done_all:
        nights = len({d for d, _ in done_all})
        new = sum(int(c.get("new") or 0) for _, c in done_all)
        resolved = sum(int(c.get("resolved") or 0) for _, c in done_all)
        bd, bc = max(done_all, key=lambda x: (int(x[1].get("new") or 0), x[0]))
        busy = {"date": bd, "new": int(bc.get("new") or 0)}
        parts = [
            f"{N.count(nights)} night{'s' if nights != 1 else ''}",
            f"{N.count(new)} new finding{'s' if new != 1 else ''}",
            f"{N.count(resolved)} resolved",
        ]
        if busy["new"]:
            parts.append(
                f"busiest night {fmt.day_month(busy['date'])} ({N.count(busy['new'])} new)"
            )
        line = " · ".join(parts)
    more = len(every) - len(runs)
    return {
        "rows": rows,
        "line": line,
        "more": more,
        "next": min(more, HISTORY_MORE),
        "shown": len(runs),
    }


def history_first(s: Session) -> dt.date | None:
    runs = _history_runs(s)
    return runs[-1].run_date if runs else None
