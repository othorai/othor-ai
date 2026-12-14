# SPDX-License-Identifier: Apache-2.0
"""Big Picture (v0.19, M19.5) for the web: the latest sealed run's computed results as facts, the
one model call, the stored report. Made once per run and language, on demand, never by the run
(rule 4); the report changes nothing, so there's no Apply (rule 6). Pure parts: briefs.big_picture.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import re
import threading
import uuid
from collections.abc import Iterator
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.briefs import big_picture as bp
from othor.briefs.models import BigPicture, Brief, BriefIssue
from othor.core.config import Settings
from othor.core.models import Company
from othor.engine.models import Run

FINDINGS = 8  # Sweep's open findings beyond the briefs' own, at most


def available(settings: Settings, s: Session, now: Any, provider: Any) -> bool:
    """A model to write with: configured, and not marked down by a recent failed call."""
    from othor.ai.gateway import model_status
    from othor.ai.providers import routing

    if routing.choice(s, "reports") is not None:  # the company's own model (0.37)
        return model_status(settings, s, now, "reports")[1] in ("ok", "capped")
    if not getattr(provider, "configured", False):
        return False
    return model_status(settings, s, now, "reports")[1] != "down"


_MAKING: dict[tuple[Any, ...], threading.Lock] = {}
_GUARD = threading.Lock()


@contextlib.contextmanager
def one_at_a_time(company_id: Any, run_id: Any, language: str) -> Iterator[None]:
    """One report written at a time per run and language in this process (0.43.3): a second
    open waits for the first and then reads what it stored, with no second model call."""
    with _GUARD:
        lock = _MAKING.setdefault((company_id, run_id, language), threading.Lock())
    with lock:
        yield


def stored(s: Session, run: Run, language: str) -> BigPicture | None:
    return s.scalars(
        sa.select(BigPicture).where(
            BigPicture.run_id == run.id,
            BigPicture.language == language,
            BigPicture.deleted_at.is_(None),
        )
    ).first()


def gather(s: Session, settings: Settings, run: Run, today: dt.date) -> bp.Facts:
    """The run's computed results as facts: each active brief's issue, Sweep's other open
    findings, and what the briefs' headline numbers mean (the Ontology's words)."""
    from othor.web import sweep_view as sv

    briefs = s.scalars(
        sa.select(Brief)
        .where(Brief.status == "active", Brief.deleted_at.is_(None))
        .order_by(Brief.position, Brief.name)
    ).all()
    from othor.briefs import shown_issue

    # #217: with sources the owner has named, each issue as its brief shows it
    named = bool(shown_issue.source_names(s, run.company_id))
    # 0.52: a company whose currency changed since the run sees each issue's words in its new one
    named = named or currency_moved(s, run)
    out, seen, headline = [], set(), []
    for b in briefs:
        # this run's own issue; else the newest before it. A rerun writes another issue for the
        # same day, so the date alone can pick an older run's issue (15 Nov 2026, indigo2)
        issue = issue_of(s, b.id, run)
        if issue is None:
            continue
        body = shown_issue.load(s, settings, issue) if named else dict(issue.body)
        out.append({"name": b.name, "href": f"/brief/{b.id}", "body": body})
        seen |= {i.get("fingerprint") for i in body.get("items") or []}
        headline += [t.get("metric") for t in body.get("tiles") or [] if t.get("metric")]
    findings: list[dict[str, Any]] = []
    spec: dict[str, Any] = {}
    rv = sv.load(s, settings, run, today)
    if rv is not None:
        spec = rv.compiled
        for c in sv.finding_rows(rv, s):
            if c["fp"] not in seen and len(findings) < FINDINGS:
                findings.append(
                    {
                        "fp": c["fp"],
                        "title": c["title"],
                        "line": c["line"],
                        "money": c["money"],
                        "state": c["state"],
                    }
                )
    metrics = [
        {"key": k, "name": m.get("name") or k, "description": m.get("description") or ""}
        for k, m in sorted((spec.get("metrics") or {}).items())
        if k in set(headline)
    ]
    names = {k: str(m.get("name") or k) for k, m in (spec.get("metrics") or {}).items()}
    return bp.facts(out, findings, metrics, names)


def make(
    s: Session,
    gateway: Any,
    company: Company,
    run: Run,
    language: str,
    f: bp.Facts,
    actor: str | uuid.UUID,
) -> tuple[BigPicture | None, str]:
    """One model call, guarded and filled; stored when enough survived. (row, guard)."""
    from othor.ai.gateway import input_hash
    from othor.core.events import record_event

    inputs = bp.model_input(f.inputs, language)
    got = gateway.complete(company.id, bp.PROMPT, bp.VERSION, inputs)
    if not got.ok:
        return None, got.guard
    rep = bp.fill(got.output, f, language)
    if rep.body is None:
        return None, rep.guard
    row = BigPicture(
        company_id=company.id,
        workspace_id=company.workspace_id or company.id,
        run_id=run.id,
        language=language,
        body={
            **rep.body,
            "run": run.number,
            "run_date": run.run_date.isoformat(),
            "spec": _spec_version(s, run),
        },
        prompt=f"{bp.PROMPT}@{bp.VERSION}",
        model_id=_model_id(s, bp.PROMPT, input_hash(bp.PROMPT, bp.VERSION, inputs, [[], []])),
        input_hash=input_hash(bp.PROMPT, bp.VERSION, inputs, [[], []]),
        guard=rep.guard,
    )
    run_id = run.id
    s.add(row)
    try:
        s.flush()
    except sa.exc.IntegrityError:
        # 0.43.3: opened twice quickly, the other request stored this run's report first (one per
        # run and language): that one is the report, not an error ("Couldn't save" on 1 Dec)
        s.rollback()
        got = s.scalars(
            sa.select(BigPicture).where(
                BigPicture.run_id == run_id,
                BigPicture.language == language,
                BigPicture.deleted_at.is_(None),
            )
        ).first()
        return got, "joined" if got is not None else "conflict"
    record_event(
        s,
        actor=actor,
        action="big_picture.made",
        object_type="big_picture",
        object_id=row.id,
        after={"run": run.number, "language": language, "guard": rep.guard},
    )
    s.commit()
    return row, rep.guard


def _spec_version(s: Session, run: Run) -> int | None:
    from othor.ontology.models import Spec

    spec = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).first()
    return spec.ontology_version if spec is not None else None


def _model_id(s: Session, prompt: str, h: str) -> str:
    from othor.ai.models import ModelCall

    row = s.scalars(
        sa.select(ModelCall)
        .where(ModelCall.prompt_id == prompt, ModelCall.input_hash == h)
        .order_by(ModelCall.created_at.desc())
        .limit(1)
    ).first()
    return row.model_id if row is not None else ""


def _legend(spec: Any) -> tuple[Any, list[dict[str, str]]]:
    """A finding's chart for Big Picture: series names and the band in a legend above, not on the
    plot (owner, 15 Nov 2026); plain words, the technical part left to the finding (v0.2 focus)."""
    import dataclasses

    items = [
        {"name": s.name, "role": s.role, "mark": "line"} for s in spec.series if spec.kind == "line"
    ]
    if spec.band is not None and spec.kind == "line":
        items.append(
            {
                "name": "Spread" if spec.band.role == "negative" else "Likely range",
                "role": spec.band.role,
                "mark": "area",
            }
        )
    marks = tuple(
        dataclasses.replace(a, label=_cap(a.label.split(" · ")[0]))
        if a.type == "region" and a.label
        else a
        for a in spec.annotations
    )
    return dataclasses.replace(spec, annotations=marks), items


def issue_of(s: Session, brief_id: Any, run: Run) -> BriefIssue | None:
    """A brief's issue for the run: its own, else the newest before it."""
    return (
        s.scalars(
            sa.select(BriefIssue).where(
                BriefIssue.brief_id == brief_id,
                BriefIssue.status == "ready",
                BriefIssue.run_id == run.id,
            )
        ).first()
        or s.scalars(
            sa.select(BriefIssue)
            .where(BriefIssue.brief_id == brief_id, BriefIssue.status == "ready")
            .where(BriefIssue.date <= run.run_date)
            .order_by(BriefIssue.date.desc(), BriefIssue.created_at.desc())
            .limit(1)
        ).first()
    )


def currency_moved(s: Session, run: Run) -> bool:
    """The company's currency is no longer the one the run wrote its words in (Settings)."""
    from othor.briefs import shown_issue
    from othor.ontology.models import Spec

    spec = s.scalar(sa.select(Spec.compiled).where(Spec.id == run.spec_id)) or {}
    return shown_issue.company_currency(s, run.company_id) != shown_issue.run_currency(spec)


_AHEAD_HREF = re.compile(r"^/brief/([0-9a-f-]{36})#ahead-(.+)$")


def forecasts_now(s: Session, settings: Settings, row: BigPicture | None) -> list[Any] | None:
    """A stored report's forecast cards in the company's currency now, when it isn't the one
    the report's run wrote in (0.52, owner 7 Dec 2026): each card is its brief's What's ahead
    card as the brief shows it today (`shown_issue.load`, made again from the run's own stored
    forecasts), never a stored figure read back. None: the report's own cards stand."""
    from othor.briefs import shown_issue

    if row is None:
        return None
    run = s.scalars(sa.select(Run).where(Run.id == row.run_id)).first()
    if run is None or not currency_moved(s, run):
        return None
    shown: dict[str, dict[str, Any]] = {}
    out = []
    for c in (row.body or {}).get("forecasts") or []:
        m = _AHEAD_HREF.match(str(c.get("href") or ""))
        if m is None:
            out.append(c)
            continue
        bid, metric = m.group(1), m.group(2)
        if bid not in shown:
            issue = issue_of(s, uuid.UUID(bid), run)
            shown[bid] = shown_issue.load(s, settings, issue) if issue is not None else {}
        card = next(
            (r.get("card") for r in shown[bid].get("ahead") or [] if r.get("metric") == metric),
            None,
        )
        out.append({**card, "href": c["href"]} if card else c)
    return out


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def range_spec(c: dict[str, Any]) -> Any:
    """A forecast card's range bar, as a ChartSpec (`briefs.ahead.range_chart`)."""
    from othor.briefs.ahead import range_chart

    return range_chart(c)


def names_of(s: Session, row: BigPicture | None) -> dict[str, str]:
    """The sources' own names for a stored report (#217)."""
    from othor.briefs import shown_issue

    return shown_issue.source_names(s, row.company_id) if row is not None else {}


def _named(v: Any, names: dict[str, str]) -> Any:
    from othor.connectors import naming

    if isinstance(v, str):
        return naming.shown(v, names)
    if isinstance(v, list):
        return [_named(x, names) for x in v]
    if isinstance(v, dict):
        return {k: v[k] if k == "chart" else _named(x, names) for k, x in v.items()}
    return v


def report(
    row: BigPicture,
    company_name: str = "",
    names: dict[str, str] | None = None,
    forecasts: list[Any] | None = None,
) -> dict[str, Any]:
    """The stored report for the panel and the email: headings and header in its language, the
    charts as ChartSpecs with their legends; `names`: the sources by their own names where its
    words quote a finding (#217), nothing stored changes; `forecasts`: the forecast cards as
    shown today (`forecasts_now`), else the stored ones."""
    from othor.core import fmt
    from othor.engine.finding_charts import shown as load

    body = _named(dict(row.body), names) if names else dict(row.body)
    if forecasts is not None:
        body["forecasts"] = forecasts
    lang = row.language if row.language in bp.HEADINGS else "en"
    findings = []
    for c in body.get("findings") or []:
        spec, legend = _legend(load(c["chart"])) if c.get("chart") else (None, [])
        findings.append({**c, "spec": spec, "legend": legend})
    run_date = body.get("run_date")
    return {
        "id": str(row.id),
        "language": lang,
        "lang_attr": lang,
        "header": bp.HEADER[lang],
        "h": bp.HEADINGS[lang],
        "subtitle": " · ".join(
            x
            for x in (
                f"From the run of {fmt.date_short(dt.date.fromisoformat(run_date))}"
                if run_date
                else "",
                company_name,
            )
            if x
        ),
        "one_line": body.get("one_line") or [],
        "summary": body.get("summary") or [],
        "kpis": body.get("kpis") or [],
        "findings": findings,
        "stakes_note": body.get("stakes_note"),
        "stakes": body.get("stakes") or [],
        "look_first": body.get("look_first") or [],
        "forecasts": [{**c, "range": range_spec(c)} for c in body.get("forecasts") or []],
        "words": body.get("words") or [],
        "footer": " · ".join(
            x
            for x in (
                f"Run #{int(body['run']):04d}" if body.get("run") else "",
                f"spec v{body['spec']}" if body.get("spec") else "",
                row.prompt,
                row.model_id,
            )
            if x
        ),
        # the email's foot: no run number in an email's plain copy (owner, 8 Dec 2026)
        "mail_footer": " · ".join(
            x
            for x in (f"spec v{body['spec']}" if body.get("spec") else "", row.prompt, row.model_id)
            if x
        ),
        "made": row.created_at,
    }


def find(s: Session, rid: str) -> BigPicture | None:
    try:
        key = uuid.UUID(rid)
    except ValueError:
        return None
    return s.scalars(
        sa.select(BigPicture).where(BigPicture.id == key, BigPicture.deleted_at.is_(None))
    ).first()


def panel(
    s: Session, settings: Settings, company: Company, now: Any, provider: Any, extended: bool
) -> dict[str, Any]:
    """Home's side panel (owner, 15 Nov 2026): the stored report, else the writing state while a
    model can write it, else "Not available right now". Normal (680 px) or extended."""
    from othor.core import fmt
    from othor.web import home_view as hv

    run = hv.latest_run(s)
    lang = company.report_language if company.report_language in bp.HEADINGS else "en"
    row = stored(s, run, lang) if run is not None else None
    return {
        "as_of": " · ".join(
            x
            for x in (
                f"From the run of {fmt.date_short(run.run_date)}" if run is not None else "",
                company.name,
            )
            if x
        ),
        "report": report(row, company.name, names_of(s, row), forecasts_now(s, settings, row))
        if row is not None
        else None,
        "writing": row is None and run is not None and available(settings, s, now, provider),
        "extended": extended,
    }
