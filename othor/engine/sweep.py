# SPDX-License-Identifier: Apache-2.0
"""The `detect` step (M6a): detectors → FDR → filters → states → findings → watches → counts.
Pure: the run and replay both call `run_sweep` on the same inputs and get the same bytes.

Its inputs: the run's outputs (series), its raw inputs (each entity's daily activity), its probe
files, and its context: the previous detecting run's findings and watch statuses, and the watches
active when the run started. The context holds only what tonight's results depend on (no change
tags, no run numbers), so two runs on the same inputs read the same context.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from othor.engine import detect, findings, matching, watches
from othor.engine.detectors.base import Context, SeriesIndex
from othor.engine.probes import assemble
from othor.engine.store import Point

# Detectors whose earlier versions are kept in the code, so a run replays with the rules it was
# made with (#138, 25 Nov 2026): changepoint 1 (a non-₹ step has no money), 2 (its linked ₹ in
# full), 3 (the share of it the step's size says, capped); rising variance 1 (the start is the
# first wide week), 2 (the week that best splits narrow from wide), 3 (as 2; its words say
# tonight's start, the one its window and money run from, #155); forecast breach 1 (outside its
# band either way is at risk), 2 (read by the number's good direction, 0.40); broken relationship
# 1 (the mean of weekly ratios), 2 (total over total, #168, 0.41); missing records 1 (a gap ends
# the day before the run), 2 (on the newest day the number has data for, 0.42.1); lead/lag 1
# (levels, in the night's pool), 2 (week-to-week changes, its own pool; owner, 10 Dec 2026);
# concentration 1 (a period with no total stops the night), 2 (it has no share, 0.61.9);
# net hiding gross 1 (a value with no row in a month is left out), 2 (it is 0, #316, 0.61.12);
# cross-source 1 (the last two periods both sources report), 2 (the last two either reports; one
# a source is missing isn't compared, #335).
# `tests/guards/test_detector_versions.py` fails when a detector past version 1 isn't here.
VERSIONED = (
    "changepoint",
    "rising_variance",
    "forecast_breach",
    "broken_relationship",
    "missing_records",
    "lead_lag",
    "bimodal_average",
    "concentration",
    "net_hiding_gross",
    "cross_source",
)
# a detector kept in VERSIONED later than the others: a context that named its versions before
# it was kept was made by its first version
FIRST_KEPT = {
    "forecast_breach": "1",
    "broken_relationship": "1",
    "missing_records": "1",
    "lead_lag": "1",
    "bimodal_average": "1",  # version 2: #426, #427 (18 Dec 2026)
    "concentration": "1",
    "net_hiding_gross": "1",  # version 2: no row in a month is 0 (#316)
    "cross_source": "1",  # version 2: a period one source is missing isn't compared (#335)
}


def sealed_versions(context: dict[str, Any]) -> dict[str, str]:
    """The detector versions a run's context names; one that named its versions before a
    detector was kept ran that detector's first version. A context naming none: the current
    ones (or, on replay, the ones its stored results recorded)."""
    named = dict(context.get("detector_versions") or {})
    if "detector_versions" in context:
        for k, v in FIRST_KEPT.items():
            named.setdefault(k, v)
    return named


# a plug-in's detectors that keep earlier versions (External Signals 2.0 step 2, 26 Nov 2026):
# named in a new run's context like the core's; a run whose context doesn't name one runs the
# version the plug-in gives for "not named" (its first, or nothing for a new test)
_PLUGIN_VERSIONED: list[str] = []


def register_versioned(name: str) -> None:
    if name not in _PLUGIN_VERSIONED and name not in VERSIONED:
        _PLUGIN_VERSIONED.append(name)


def versioned() -> tuple[str, ...]:
    return (*VERSIONED, *sorted(_PLUGIN_VERSIONED))


def current_versions() -> dict[str, str]:
    """What a new run writes into its context (`detector_versions`), sealed with its inputs."""
    from othor.engine.detectors import REGISTRY

    return {name: REGISTRY[name].version for name in versioned() if name in REGISTRY}


def stored_versions(results: list[dict[str, Any]]) -> dict[str, str]:
    """For a run sealed before its context named versions: the version each detector recorded on
    its results (every result of one detector in one run carries the same one). A detector with
    no stored result runs its current version: it has nothing to reproduce."""
    out: dict[str, str] = {}
    for r in results:
        if r.get("detector") in versioned() and r.get("version"):
            out.setdefault(str(r["detector"]), str(r["version"]))
    return out


_LIVE = ("open", *findings.HELD)  # what counts as open last night (a held finding included)


@dataclass
class SweepOut:
    results: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    watches: list[dict[str, Any]]
    doc: dict[str, Any]


def run_sweep(
    spec: dict[str, Any],
    spec_hash: str,
    run_date: dt.date,
    inputs: list[Point],
    outputs: list[Point],
    probe_files: dict[str, dict[str, Any]],
    context: dict[str, Any],
) -> SweepOut:
    from othor.engine.ledger import sha
    from othor.ontology.compiler.api import canonical

    probes = assemble(spec.get("probes") or {}, probe_files, inputs, outputs)
    record = context.get("forecasts") or {}
    ctx = Context(
        spec,
        spec_hash,
        run_date,
        SeriesIndex(outputs),
        probes,
        context.get("holds") or {},
        {**record, "goals": context.get("goals") or []},
        context.get("run_inputs") or {},
        # the detector versions the run was made with (#138); none named: the current ones
        versions=sealed_versions(context),
    )
    previous = context.get("previous_findings", [])
    watch_status = context.get("watch_status", [])
    if "previous" in context:  # #153: a night made from 0.39.1 never carries a later night's state
        previous, watch_status = findings.not_later(
            previous, watch_status, (context["previous"] or {}).get("detecting"), run_date
        )
    # broken relationship 6 (#240): the date each carried item opened with, where its words'
    # numbers are measured (a sealed run input: the previous findings are in the context)
    ctx.opened = findings.opened_dates(previous)
    # #142: a finding open last night stays open while q ≤ the keep bar; a run input, so a
    # run sealed before it (no `fdr_keep` in its context) replays unchanged
    keep = context.get("fdr_keep")
    if keep is not None:
        live = frozenset(f["fingerprint"] for f in previous if f.get("status") in _LIVE)
        det = detect.run(ctx, open_before=live, keep_q=Decimal(str(keep["q"])))
    else:
        det = detect.run(ctx)
    fnd = findings.build(det.results, previous, run_date, keep=keep)
    # a finding that reads a record Othor AI decided (Let Othor AI decide, v0.12) is at most
    # Assessed · Medium until the owner confirms the record (non-negotiable 6)
    decided = set(spec.get("decided_by_ai") or [])
    for f in fnd:
        if f.get("family") in decided:
            f["decided_by_ai"] = True
            if f.get("confidence") == "high":
                f["confidence"] = "medium"
    from othor.engine import finding_charts, sweep_charts, sweep_text

    # figure style 13: a forecast breach's words take its chart's figures into their group
    tops = sweep_charts.breach_tops(r.as_json() for r in det.results)
    with sweep_text.chart_tops(tops):
        for f in fnd:  # words and chart from computed values only; replay covers both
            f["text"] = sweep_text.words(f, spec)
            if f["status"] in ("open", *findings.HELD):
                f["chart"] = finding_charts.build(f, ctx.series, spec, ctx.probes)
    ws = watches.evaluate(
        context.get("watches", []),
        ctx.series,
        det.results,
        {w["id"]: w for w in watch_status},
        run_date,
    )
    counts = findings.counts(fnd, ws, det.counts()["suppressed"])
    results = [r.as_json() for r in det.results]
    doc = {
        "tests": det.counts()["tests"],
        "counts": counts,
        "below_materiality": det.counts()["below_materiality"],
        "coverage": [c.as_json() for c in det.coverage],
        "results_hash": sha(canonical(results).encode()),
        "findings_hash": sha(canonical(fnd).encode()),
        "watches": ws,
        "matches": matching.compute(spec, probe_files),
    }
    return SweepOut(results, fnd, ws, doc)


def carry_context(
    previous: list[dict[str, Any]],
    watch_rows: list[dict[str, Any]],
    status: list[dict[str, Any]],
    holds: dict[str, Any] | None = None,
    tests_before: int | None = None,
) -> dict[str, Any]:
    """The context for tonight from the previous detecting run's outputs, the watch table and
    the owner's snoozes and mutes active when the run started. From #142 it also carries the
    bar to stay open and the previous run's test count (`fdr_keep`)."""
    holds = holds or {}
    keep: dict[str, Any] = {"q": str(detect.KEEP_Q)}
    if tests_before is not None:
        keep["tests_before"] = int(tests_before)
    # a finding's own body, without what only describes last night (its tag and day count)
    drop = ("change", "days_open", "text", "chart")
    return {
        "previous_findings": sorted(
            ({k: v for k, v in f.items() if k not in drop} for f in previous),
            key=lambda f: f["fingerprint"],
        ),
        "watches": watch_rows,
        "watch_status": sorted(
            (
                {"id": w["id"], "status": w["status"], "breached_since": w.get("breached_since")}
                for w in status
            ),
            key=lambda w: w["id"],
        ),
        "holds": {
            "snoozes": sorted(
                (
                    {"fingerprint": s["fingerprint"], "until": s["until"]}
                    for s in holds.get("snoozes", [])
                ),
                key=lambda s: (s["fingerprint"], s["until"]),
            ),
            "mutes": sorted(
                ({"pattern": m["pattern"]} for m in holds.get("mutes", [])),
                key=lambda m: m["pattern"],
            ),
        },
        "fdr_keep": keep,
    }
