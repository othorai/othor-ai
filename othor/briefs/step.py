# SPDX-License-Identifier: Apache-2.0
"""The run's `brief` step (M8): one issue per active brief, from the run's own files only. The
run and replay call the same function, so replay reproduces every issue byte for byte. No
model: prose rewrites happen after seal, outside the run (`othor.briefs.rewrite`)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from othor import figures, night_facts
from othor.briefs import scope, sections, since_week
from othor.briefs.assemble import assemble
from othor.core.numbers import N
from othor.engine.ledger import sha
from othor.engine.store import Point, RunFiles, read_json, read_points, with_run_inputs
from othor.ontology.compiler.api import canonical

BRIEFS = "briefs.json"


def stale_as_of(spec: dict[str, Any], coverage: dict[str, Any]) -> dict[str, dt.date]:
    """A metric whose source wasn't read tonight, with the last good read of that source."""
    sources = coverage.get("sources") or {}
    out: dict[str, dt.date] = {}
    for m in coverage.get("stale_metrics") or []:
        days = [
            dt.date.fromisoformat(str(sources[s]["last_good"]))
            for s in (spec.get("metrics", {}).get(m, {}).get("sources") or [])
            if s in sources and sources[s].get("status") != "read" and sources[s].get("last_good")
        ]
        if days:
            out[m] = min(days)
    return out


def unread_sources(spec: dict[str, Any], coverage: dict[str, Any]) -> dict[str, list[str]]:
    """Each stale metric's sources that couldn't be read tonight, in the spec's order (brief rules
    20, #327): those whose status is stale, as `compute` marks a number stale and the weather line
    names them, so a number made from two sources waits for the one that wasn't read, not both."""
    sources = coverage.get("sources") or {}
    return {
        m: [
            str(s)
            for s in (spec.get("metrics", {}).get(m, {}).get("sources") or [])
            if s in sources and sources[s].get("status") == "stale"
        ]
        for m in stale_as_of(spec, coverage)
    }


def make(
    spec: dict[str, Any],
    run_date: dt.date,
    context: dict[str, Any],
    findings: list[dict[str, Any]],
    watches: list[dict[str, Any]],
    forecast: dict[str, Any],
    points: list[Point],
    outputs_doc: dict[str, Any],
    reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Every active brief's issue (`_make`); from figure style 10 (0.48 F3) each issue keeps its
    figures and meaning words as tokens beside its text (`tokens`, `othor.core.figtrace`), so a
    page, the email and the PDF write them again through today's one formatter."""
    from othor.core import figtrace
    from othor.engine.sweep_text import v6

    args = (spec, run_date, context, findings, watches, forecast, points, outputs_doc, reference)
    if not v6():
        return _make(*args)
    # one recording per brief: an issue's tokens never depend on which other briefs were made
    # that night (a brief's first issue, made at once, is the night's byte for byte)
    recs: dict[str, figtrace.Rec] = {}
    doc = _make(*args, recs=recs)
    for one in doc["issues"]:
        rec = recs.get(str(one["brief_id"]))
        got = figtrace.tokenise(one["issue"], rec) if rec is not None else None
        if got is not None:
            one["issue"]["tokens"] = got
    return doc


def _make(
    spec: dict[str, Any],
    run_date: dt.date,
    context: dict[str, Any],
    findings: list[dict[str, Any]],
    watches: list[dict[str, Any]],
    forecast: dict[str, Any],
    points: list[Point],
    outputs_doc: dict[str, Any],
    reference: dict[str, Any] | None = None,
    recs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Every active brief's issue. `recs` (figure style 10): what each brief's formatters wrote,
    by brief id, for its tokens. `reference`: the default brief's version, for a preview of
    one brief (its count goes in a focused brief's quiet line)."""
    sweep = outputs_doc.get("sweep") or {}
    from othor.briefs import rules

    if rules.at_least(night_facts.RULES):
        # 0.51: every issue reads the findings with the night's facts (their tag, first night
        # and nights open), the same the record stores and the pages read
        findings = night_facts.apply(
            findings,
            night_facts.finding_facts(
                findings,
                list(context.get("previous_findings") or []),
                run_date,
                context.get("history"),
            ),
        )
    ind = {w["id"]: w for w in context.get("watches") or []}
    ws = [
        {
            **w,
            "indicator": (ind.get(w["id"]) or {}).get("indicator"),
            "from_finding": (ind.get(w["id"]) or {}).get("from_finding"),
        }
        for w in watches
    ]
    stale = stale_as_of(spec, outputs_doc.get("coverage") or {})
    unread = unread_sources(spec, outputs_doc.get("coverage") or {})
    issues = []

    def one(v: dict[str, Any]) -> dict[str, Any]:
        if recs is None:
            return _one(v)
        from othor.core import figtrace

        with figtrace.recording() as rec:
            for f in findings:
                figtrace.prime(rec, (f.get("text") or {}).get("tokens"))
            got = _one(v)
        recs[str(v["id"])] = rec
        return got

    def _one(v: dict[str, Any]) -> dict[str, Any]:
        return assemble(
            spec,
            v,
            run_date=run_date,
            findings=[dict(f) for f in findings],
            watches=ws,
            goals=forecast.get("goals_shown") or forecast.get("goals") or [],
            record=(context.get("forecasts") or {}).get("of_record") or [],
            points=points,
            sweep_counts=sweep.get("counts") or {},
            tests=figures.tests_run(sweep),
            stale_as_of=stale,
            unread_sources=unread,
            forecast=forecast,
        )

    briefs = list(context.get("briefs") or [])
    made = [one(v) for v in briefs]
    by_default = next((i for v, i in zip(briefs, made, strict=True) if v.get("default")), None)
    for v, issue in zip(briefs, made, strict=True):
        if scope.focus(spec, v) is not None and not issue.get("items"):
            # a focused brief with nothing new tonight says where the rest is (Option A, owner
            # 20 Nov 2026): the default brief's count tonight, else the same ranking unscoped
            ref = by_default if by_default is not None else one(reference or _unscoped(spec))
            issue["focus_note"] = focus_note(str(v.get("name") or ""), ref)
    for v, issue in zip(briefs, made, strict=True):
        # 0.28.5: "Since last week", from tonight's findings and the stored nights; only when
        # there's something to say, so an issue without it keeps its bytes
        week = since_week.build(
            spec,
            v,
            run_date,
            [dict(f) for f in findings],
            context.get("history"),
            [i["fingerprint"] for i in issue.get("items") or []],
        )
        if week:
            issue["week"] = week
        extra = sections.build_all(spec, v, run_date, findings, ws, points, context, outputs_doc)
        if extra:  # only then, so an issue without a plug-in section keeps its bytes
            issue["sections"] = extra
        if rules.at_least(18):  # 0.61.0: "Also worth a look", after the ranked items
            from othor.briefs import also

            after = len(issue.get("items") or []) + 1  # numbered after the items, never the lead
            found = [dict(f) for f in findings]
            got = also.items(spec, v, run_date, found, points, context.get("also_inputs"), after)
            if got:
                issue["also_items"] = got
        issues.append({"brief_id": v["id"], "version": v["number"], "issue": issue})
    return {"issues": issues}


FOCUS_NOTE = "Nothing new on {name}"


def _unscoped(spec: dict[str, Any]) -> dict[str, Any]:
    """The default brief as the first run makes it, with no picked numbers: the whole company's
    ranking, for a run whose briefs don't say which one is the default."""
    from othor.briefs.assemble import default_version

    return {**default_version(spec), "id": "default", "number": 0, "headline": []}


def focus_note(name: str, ref: dict[str, Any]) -> str:
    """ "Nothing new on Dispatch · Leadership has 3 items": the count is the reference issue's
    own items, from code."""

    n = len(ref.get("items") or [])
    line = FOCUS_NOTE.format(name=name)
    if n:
        other = str((ref.get("brief") or {}).get("name") or "")
        line += f" · {other} has {N.count(n)} item{'s' if n != 1 else ''}"
    return line


def also_inputs(files: RunFiles) -> dict[str, Any]:
    """Brief rules 18 (0.61.0): the night's stored results and probes, which "Also worth a look"
    reads (Sweep › Also found's and chart A's inputs)."""
    return {
        "results": read_json(files.outputs / "detection.json") or [],
        "probes": {
            p.stem.removeprefix("probes_"): read_json(p) or {}
            for p in sorted(files.inputs.glob("probes_*.json"))
        },
    }


def from_files(files: RunFiles, spec: dict[str, Any], run_date: dt.date) -> dict[str, Any]:
    from othor.briefs.rules import brief_rules, sealed_in
    from othor.briefs.values import figure_style

    outputs_doc = read_json(files.outputs_json) or {}
    context = read_json(files.inputs / "context.json")
    # by the rules its context sealed (0.39.2), as replay makes them: a run resumed after an
    # upgrade still makes the issues its inputs promise; and in its figure style (0.48: a brief's
    # figures and goal words are gated by figure style 9, as a finding's are)
    with (
        brief_rules(sealed_in(context, "brief_rules")),
        figure_style(sealed_in(context, "figure_style")),
    ):
        return make(
            spec,
            run_date,
            {**with_run_inputs(context or {}, files), "also_inputs": also_inputs(files)},
            read_json(files.outputs / "findings.json") or [],
            read_json(files.outputs / "watches.json") or [],
            read_json(files.outputs / "forecasts.json") or {},
            read_points(files.series),
            outputs_doc,
        )


def summary(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "issues": len(doc["issues"]),
        "quiet": sum(1 for i in doc["issues"] if i["issue"]["quiet"]),
        "hash": sha(canonical(doc).encode()),
    }


def preview(
    files: RunFiles,
    spec: dict[str, Any],
    run_date: dt.date,
    version: dict[str, Any],
    points: list[Point] | None = None,
) -> dict[str, Any]:
    """A brief version against a sealed run's own files: the same function the run calls, so
    Edit brief's "Today with this change" and New brief's "tomorrow's brief" are what the next
    run would make from the same data (4c1, 4d2–4d6). `points`: the run's points as a page
    already holds them (`run_cache.points`, the same points in the same order); else read."""
    outputs_doc = read_json(files.outputs_json) or {}
    night = with_run_inputs(read_json(files.inputs / "context.json") or {}, files)
    ref = next((b for b in night.get("briefs") or [] if b.get("default")), None)
    context = {**night, "briefs": [version], "also_inputs": also_inputs(files)}
    doc = make(
        spec,
        run_date,
        context,
        read_json(files.outputs / "findings.json") or [],
        read_json(files.outputs / "watches.json") or [],
        read_json(files.outputs / "forecasts.json") or {},
        read_points(files.series) if points is None else points,
        outputs_doc,
        reference=None if version.get("default") else ref,
    )
    return dict(doc["issues"][0]["issue"]) if doc["issues"] else {}
