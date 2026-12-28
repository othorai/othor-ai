# SPDX-License-Identifier: Apache-2.0
"""`othor replay <run_id>` (docs/02): re-execute a run from its stored inputs and compare the
outputs byte for byte (canonical JSON). Writes nothing; a model's stored text is never
regenerated (from M8, a brief's prose rewrite sits outside replay; its issues are replayed)."""

from __future__ import annotations

import functools
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa

from othor.engine.compute import compute
from othor.engine.context import EngineContext
from othor.engine.ledger import sha
from othor.engine.models import Run
from othor.engine.orchestrator import AHEAD, BRIEF_KINDS, load_inputs
from othor.engine.store import RunFiles, read_json
from othor.ontology.compiler.api import canonical
from othor.ontology.models import Spec


@dataclass
class Replay:
    number: int
    ok: bool
    output_hash: str | None
    replayed_hash: str
    diff: list[str] = field(default_factory=list)


def replay(ctx: EngineContext, run_id: uuid.UUID) -> Replay:
    """Inside the run's company scope; money in the run's currency, and figures in the run's
    style, as the night wrote them."""
    from othor.briefs.rules import brief_rules
    from othor.briefs.values import figure_style
    from othor.charts.spec import chart_tz
    from othor.core import fmt
    from othor.engine.orchestrator import run_currency, run_timezone

    with ctx.sf() as s:
        run = s.scalars(sa.select(Run).where(Run.id == run_id)).one()
        s.expunge_all()
    with (
        fmt.money_style(run_currency(ctx, run_id)),
        figure_style(sealed_style(ctx.settings, run)),
        brief_rules(sealed_rules(ctx.settings, run)),
        chart_tz(run_timezone(ctx, run_id)),
    ):
        return _replay(ctx, run_id)


def _sealed(settings: Any, run: Run, key: str) -> str | None:
    """A rule a run sealed in its context; a context sealed before names none: "1". A run with no
    stored context (none was written) runs as tonight (None)."""
    from othor.engine.orchestrator import CONTEXT

    path = RunFiles(settings.runs_dir(run.company_id), run.id).inputs / CONTEXT
    try:
        st = path.stat()
    except OSError:
        return None  # no stored context, as `read_json` reads it
    return _sealed_rules(str(path), st.st_mtime_ns, st.st_size).get(key)


@functools.lru_cache(maxsize=256)
def _sealed_rules(path: str, mtime_ns: int, size: int) -> dict[str, str | None]:
    """The rules a stored context names, read once per file as it is on disk (Home speed, 8 Dec
    2026: Home asked 17–33 times per view, each a read of the whole context, 11 ms each on
    othor.ai). Keyed by the file's time and size, so a context written again is read again."""
    from pathlib import Path

    from othor.briefs.rules import sealed_in

    context = read_json(Path(path))
    return {k: sealed_in(context, k) for k in ("figure_style", "brief_rules")}


def sealed_style(settings: Any, run: Run) -> str | None:
    """The figure style a run sealed in its context (#157)."""
    return _sealed(settings, run, "figure_style")


def sealed_rules(settings: Any, run: Run) -> str | None:
    """The rules its brief issues were made by (`brief_rules`, 0.39.2)."""
    return _sealed(settings, run, "brief_rules")


def made_with(context: dict[str, Any], stored: list[dict[str, Any]]) -> dict[str, str]:
    """The detector versions a night was made with: the ones its context names, and for a
    detector it doesn't name (sealed before #138, or before the detector was kept), the one its
    stored results recorded."""
    from othor.engine.sweep import stored_versions

    return {**stored_versions(stored), **(context.get("detector_versions") or {})}


def _replay(ctx: EngineContext, run_id: uuid.UUID) -> Replay:
    with ctx.sf() as s:
        run = s.scalars(sa.select(Run).where(Run.id == run_id)).one()
        spec = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one()
        s.expunge_all()
    if run.output_hash is None:
        raise ValueError(f"run #{run.number:04d} hasn't sealed: nothing to replay")
    files = RunFiles(ctx.settings.runs_dir(run.company_id), run.id)
    raw = files.manifest.read_bytes()
    diff: list[str] = []
    if sha(raw) != run.input_hash:
        diff.append("inputs: the stored snapshot doesn't match the run's input hash")
    doc = json.loads(raw)
    inputs = load_inputs(files, spec.compiled, doc)
    out = compute(inputs)
    if "size" not in json.loads(files.outputs_json.read_bytes()):
        # #76 (25 Nov 2026) added the company's size to every run's outputs; a run sealed before
        # it has none, and nothing read it then
        out.doc.pop("size", None)
    goals: list[Any] = []
    fdoc: dict[str, Any] = {"goals": goals}
    if run.kind != "manual":  # the forecast step, from the same outputs (M7)
        from othor.engine.forecast import store as fstore
        from othor.engine.forecast.confidence import sealed_confidence_rules
        from othor.engine.forecast.goals_v2 import sealed_goal_rules
        from othor.engine.ledger import last_sealed
        from othor.engine.orchestrator import (
            CONTEXT,
            brief_headlines,
            forecast_prev,
            forecast_summary,
            prev_forecasts,
        )

        with ctx.sf() as s:
            before = last_sealed(s, before=run.number)
        first = before is None
        # #153: the run its context recorded (by date); a run made before: by number, as then
        prev = prev_forecasts(
            forecast_prev(
                files,
                read_json(files.inputs / CONTEXT) or {},
                RunFiles(ctx.settings.runs_dir(run.company_id), before.id) if before else None,
            )
        )
        fdoc, ahead = fstore.tonight(
            spec.compiled,
            inputs.run_date,
            out.points,
            kind=run.kind,
            first=first,
            confidence_rules=sealed_confidence_rules(read_json(files.inputs / CONTEXT)),
            prev=prev,
            also=brief_headlines(
                read_json(files.inputs / CONTEXT) or {}, spec.compiled, out.points
            ),
            goal_rules=sealed_goal_rules(read_json(files.inputs / CONTEXT)),
        )
        out.doc["forecast"] = forecast_summary(fdoc)
        goals = fdoc["goals"]
        diff += _same_file(files.outputs / AHEAD, ahead, "forecasts ahead")
        # Members 3.0 (0.50): the covered parts, only where the context sealed them
        from othor.engine.orchestrator import PARTS, parts_doc, parts_summary

        pdoc = parts_doc(
            spec.compiled, inputs.run_date, out.points, read_json(files.inputs / CONTEXT) or {}
        )
        if pdoc is not None:
            out.doc["forecast_parts"] = parts_summary(pdoc)
            diff += _same_file(files.outputs / PARTS, pdoc, "forecasts for covered parts")
    if run.kind not in ("manual", "fixture"):  # neither runs Sweep
        from othor.engine.orchestrator import sweep_inputs
        from othor.engine.sweep import run_sweep

        extra = sweep_inputs(files, spec.compiled, doc)
        stored = read_json(files.outputs / "detection.json") or []
        sw = run_sweep(
            spec.compiled,
            spec.hash,
            inputs.run_date,
            inputs.points,
            out.points,
            extra["probe_files"],
            {
                **extra["context"],
                "detector_versions": made_with(extra["context"], stored),
                "goals": goals,
            },
        )
        out.doc["sweep"] = sw.doc
        if run.kind in BRIEF_KINDS:  # the brief issues (M8), from the same outputs
            from othor.briefs import step as brief_step

            bdoc = brief_step.make(
                spec.compiled,
                inputs.run_date,
                # brief rules 18: "Also worth a look" reads the stored results and probes
                {**extra["context"], "also_inputs": brief_step.also_inputs(files)},
                sw.findings,
                sw.watches,
                fdoc,  # the whole forecasts doc, as the run reads forecasts.json (M19.4)
                out.points,
                out.doc,
            )
            out.doc["briefs"] = brief_step.summary(bdoc)
            # 0.51: the night's facts record, where its rules made one (brief rules 13)
            from othor import night_facts
            from othor.engine.orchestrator import night_facts_doc

            facts = night_facts_doc(
                read_json(files.inputs / CONTEXT), inputs.run_date, bdoc, out.doc, sw.findings
            )
            if facts is not None:
                out.doc["facts"] = night_facts.summary(facts)
                diff += _same_file(files.outputs / night_facts.FILE, facts, "night facts")
            diff += _weather(
                ctx,
                run,
                spec.compiled,
                inputs.run_date,
                sw.findings,
                weather_goals(fdoc),
                out,
                ahead=ahead,
                watches=extra["context"].get("watches") or [],
                status=sw.watches,
                briefs=extra["context"].get("briefs") or [],
            )
    new = canonical(out.doc).encode()
    stored = files.outputs_json.read_bytes()
    if new != stored:
        diff += _diff(json.loads(stored), json.loads(new))
    h = sha(new)
    return Replay(run.number, not diff and h == run.output_hash, run.output_hash, h, diff)


def weather_goals(fdoc: dict[str, Any]) -> list[Any]:
    """The goals the run's weather read (#170: the brief's one source from rules 4)."""
    from othor.briefs.weather import goals_of

    return goals_of(fdoc)


def _weather(
    ctx: EngineContext,
    run: Run,
    spec: dict[str, Any],
    run_date: Any,
    findings: list[dict[str, Any]],
    goals: list[Any],
    out: Any,
    *,
    ahead: dict[str, Any] | None,
    watches: list[dict[str, Any]],
    status: list[dict[str, Any]],
    briefs: list[dict[str, Any]],
) -> list[str]:
    """The run's weather (v0.12) and its outlook, recomputed from the same outputs (and the
    previous brief run's sealed files), byte for byte against its stored `weather.json`; each
    brief's own (part 1c) against `weather_briefs.json`. A run sealed before either has none,
    and nothing to compare."""
    from othor.briefs import weather
    from othor.engine.orchestrator import CONTEXT, brief_prev

    outputs = RunFiles(ctx.settings.runs_dir(run.company_id), run.id).outputs
    path, per_brief = outputs / weather.WEATHER, outputs / weather.BRIEFS
    if not path.exists() and not per_brief.exists():
        return []
    with ctx.sf() as s:
        prev = brief_prev(s, run.number, read_json(outputs.parent / "inputs" / CONTEXT) or {})
        s.expunge_all()
    same: dict[str, Any] = {
        "kind": run.kind,
        "first_brief": prev is None,
        "findings": findings,
        "goals": goals,
        "outputs_doc": out.doc,
        "points": out.points,
        "ahead": ahead,
        "watches": watches,
        "watch_status": status,
        "previous": None
        if prev is None
        else weather.previous_of(RunFiles(ctx.settings.runs_dir(run.company_id), prev.id)),
        # 0.27.4: the rule of the version that sealed the run, so older runs replay unchanged
        "strict": weather.strict_for(run.image_version),
    }
    diff = _same_file(path, weather.make(spec, run_date, **same), "weather")
    if per_brief.exists():
        doc = weather.for_briefs(spec, run_date, briefs, **same)
        diff += _same_file(per_brief, doc, "brief weather")
    return diff


def _same_file(path: Any, doc: Any, name: str) -> list[str]:
    """A document written by the run, recomputed: byte for byte against the stored file. A run
    sealed before the file existed has nothing to compare."""
    if not path.exists():
        return []
    if canonical(doc).encode() == path.read_bytes():
        return []
    return [f"{name}: " + d for d in _diff(json.loads(path.read_bytes()), doc)] or [name]


def _diff(a: Any, b: Any, path: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out: list[str] = []
        for k in sorted(set(a) | set(b)):
            out += _diff(a.get(k), b.get(k), f"{path}.{k}" if path else k)
        return out
    if a != b:
        return [f"{path}: stored {canonical(a)[:120]} · replayed {canonical(b)[:120]}"]
    return []
