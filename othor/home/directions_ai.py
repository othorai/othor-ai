# SPDX-License-Identifier: Apache-2.0
"""Good direction suggestions (Business Model 2.8, 0.40; `good_direction` v1): for each number
with no good direction yet, code first (a goal's way, or its name,
`ontology.good_direction.from_name`), applied directly in one Business Model version as for a
new number (owner, 26 Nov 2026, option a); then Othor AI for the rest, from the numbers' keys,
names, descriptions, units and kinds only (no values, no rows), each one proposal in To review
(kind `direction`), never applied on its own; a range's ends are computed by code from the
number's own last 12 months (p10–p90, rounded), never taken from the model. With no
model (off, down, or nothing usable), the unclear numbers get no proposal and keep no setting.

Run after seal, outside the run (`run_job.draft_directions`), and once for an existing company
with `othor admin suggest-directions <slug>`. Inside the company's tenant scope.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor import figures
from othor.core.events import SYSTEM_ACTOR, record_event
from othor.core.numerals import numerals
from othor.engine.models import Proposal
from othor.ontology import good_direction as gd
from othor.ontology import service

PROMPT = ("good_direction", "v1")
KIND = figures.DIRECTION_KIND
REASON = {
    "up": "Its name says more is better.",
    "down": "Its name says less is better.",
}
REASON_AI = "Othor AI read it from the number’s name and description."


def fingerprint(key: str) -> str:
    return f"direction:{key}"[:64]


def waiting(s: Session) -> dict[str, dict[str, Any]]:
    """The listed numbers in use with no good direction yet, by key."""
    return {
        r.key: dict(r.body or {})
        for r in service.active(s, ["metric"])
        if figures.is_listed(r.body or {})
        and (r.body or {}).get("status", "active") in ("active", "needs_source")
        and not (r.body or {}).get("good_when")
    }


def asked(s: Session) -> set[str]:
    """Every number a direction proposal was made for, whatever the owner decided."""
    return {
        str((ev or {}).get("metric"))
        for ev in s.scalars(sa.select(Proposal.evidence).where(Proposal.kind == KIND))
    }


def inputs_of(metrics: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {
        "numbers": [
            {
                "key": k,
                "name": str(b.get("name") or k),
                "description": str(b.get("description") or ""),
                "unit": str(b.get("unit") or "inr"),
                "kind": str(b.get("kind") or "flow"),
            }
            for k, b in sorted(metrics.items())
        ]
    }


def clean(out: Any, metrics: dict[str, dict[str, Any]]) -> dict[str, tuple[str, str]]:
    """The model's choice and reason for known keys; a range on a total over a period is not a
    choice it can make (dropped); a reason with a number in it is replaced (rule 1)."""
    got: dict[str, tuple[str, str]] = {}
    items = (out or {}).get("directions") if isinstance(out, dict) else None
    for r in items or []:
        if not isinstance(r, dict):
            continue
        key, way = str(r.get("key") or ""), str(r.get("choice") or "")
        if key not in metrics or way not in gd.WAYS:
            continue
        if way == "range" and not gd.can_range(metrics[key]):
            continue
        reason = " ".join(str(r.get("reason") or "").split())[:240]
        if not reason or numerals(reason):
            reason = REASON_AI
        got[key] = (way, reason)
    return got


def suggested_range(
    m: dict[str, Any], key: str, points: list[Any], today: dt.date
) -> tuple[Decimal, Decimal] | None:
    """A range's ends: the number's p10–p90 over its last 12 months at its own grain, rounded."""
    return gd.usual_range(gd.last_year(points, key, str(m.get("grain") or "month"), today))


@dataclass
class Pass:
    """What one pass did: code's choices applied in one version, Othor AI's drafts made."""

    applied: list[str] = field(default_factory=list)
    drafts: list[Proposal] = field(default_factory=list)
    version: int | None = None


REASON_APPLY = "Good direction from the numbers' names"


def suggest(
    s: Session,
    gateway: Any,
    company_id: uuid.UUID,
    *,
    spec: dict[str, Any],
    points: list[Any],
    today: dt.date,
    actor: str = SYSTEM_ACTOR,
) -> Pass:
    """For every number with no good direction (owner, 26 Nov 2026, option a): code's choice,
    from a goal's way or the number's name, is applied directly as for a new number (one
    Business Model version for the pass, "From its name", its events; Undo takes it back);
    the rest go to Othor AI, each a To review draft (low confidence) unless asked before.
    `gateway` None, or no answer: the unclear numbers stay unset. A number the owner set is
    never touched (it has a setting, so it isn't waiting)."""
    from othor.engine.detectors.common import spec_goals

    goals = spec_goals(spec)
    todo = waiting(s)
    out = Pass()
    if not todo:
        return out
    code: dict[str, str] = {}
    known = {
        **(spec.get("metrics") or {}),
        **{r.key: r.body for r in service.active(s, ["metric"])},
    }
    for k, b in todo.items():
        way = gd.goal_way(goals, k, known) or gd.from_name(k, b)
        if way is not None:
            code[k] = way
    before = asked(s)
    rest = {k: b for k, b in todo.items() if k not in code and k not in before}
    # Othor AI first, before this session writes (the gateway logs its call on its own
    # connection; SQLite would wait on this session's write)
    got: dict[str, tuple[str, str]] = {}
    if rest and gateway is not None:
        res = gateway.complete(company_id, *PROMPT, inputs_of(rest))
        got = clean(res.output if res.ok else None, rest)
    if code:
        recs = {r.key: r for r in service.active(s, ["metric"]) if r.key in code}
        changes = [
            service.put(
                "metric", k, gd.body_with(recs[k].body, code[k], by="name", at=None), exact=True
            )
            for k in sorted(code)
        ]
        v = service.apply(s, changes, actor=actor, reason=REASON_APPLY)
        if v is not None:
            out.version = v.number
            for c in changes:
                changed(s, actor, c.key, recs[c.key].body, c.body, v.number)
            out.applied = sorted(code)
    for k, (way, reason) in sorted(got.items()):
        m = rest[k]
        bounds = suggested_range(m, k, points, today) if way == "range" else None
        p = Proposal(
            kind=KIND,
            text=f"{m.get('name') or k}: {gd.PHRASE[way]}"[:500],
            evidence={
                "metric": k,
                "way": way,
                "low": f"{bounds[0]:f}" if bounds else None,
                "high": f"{bounds[1]:f}" if bounds else None,
                "by": "othor_ai",
                "reason": reason,
                "confidence": "low",
                "prompt": "@".join(PROMPT),
            },
            origin={"rule": "good_direction"},
            fingerprint=fingerprint(k),
            status="open",
            run_id=None,
        )
        s.add(p)
        s.flush()
        record_event(
            s,
            actor=SYSTEM_ACTOR,
            action="proposal.created",
            object_type="proposal",
            object_id=p.id,
            after={"kind": KIND, "fingerprint": p.fingerprint, "by": "othor_ai", "way": way},
        )
        out.drafts.append(p)
    return out


def for_company(
    s: Session, gateway: Any, company_id: uuid.UUID, settings: Any, today: dt.date
) -> Pass:
    """The pass for one company, on its last finished run's spec and points (a range's ends
    need them); a company with no run yet gets code's and Othor AI's choices with no range
    ends. Inside the company's tenant scope."""
    from othor.engine.models import Run
    from othor.engine.store import RunFiles, read_points
    from othor.ontology.models import Spec

    run = s.scalars(
        sa.select(Run)
        .where(Run.status.in_(("done", "partial")))
        .order_by(Run.number.desc())
        .limit(1)
    ).first()
    spec: dict[str, Any] = {}
    points: list[Any] = []
    if run is not None:
        row = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).first()
        spec = dict(row.compiled) if row else {}
        path = RunFiles(settings.runs_dir(company_id), run.id).series
        points = read_points(path) if path.exists() else []
        today = run.run_date  # the range ends: the 12 months its points reach
    out = suggest(s, gateway, company_id, spec=spec, points=points, today=today)
    if out.version is not None:  # applies from tonight's run, as any Business Model version
        from othor.core.models import Company
        from othor.ontology.compiler import compile_version

        co = s.scalars(sa.select(Company).where(Company.id == company_id)).first()
        if co is not None:
            compile_version(s, co, actor=SYSTEM_ACTOR)
    return out


def chosen(p: Proposal) -> dict[str, Any]:
    """What Accept applies: the owner's pick from the row when it made one, else the suggestion."""
    ev = p.evidence or {}
    return dict(
        ev.get("chosen") or {"way": ev.get("way"), "low": ev.get("low"), "high": ev.get("high")}
    )


def changes(s: Session, p: Proposal) -> list[Any]:
    """The Ontology change an accepted direction writes: the number's good direction, set by
    its name or Othor AI when the owner took the suggestion as it was, else by the owner."""
    ev = p.evidence or {}
    rec = next((r for r in service.active(s, ["metric"]) if r.key == ev.get("metric")), None)
    if rec is None:
        return []
    c = chosen(p)
    same = c.get("way") == ev.get("way") and (
        c.get("way") != "range"
        or (_d(c.get("low")), _d(c.get("high"))) == (_d(ev.get("low")), _d(ev.get("high")))
    )
    by = str(ev.get("by") or "othor_ai") if same else "you"
    at = dt.date.fromisoformat(c["at"]) if c.get("at") else None
    body = gd.body_with(rec.body, str(c["way"]), low=c.get("low"), high=c.get("high"), by=by, at=at)
    return [service.put("metric", rec.key, body, {"proposal": str(p.id)})]


def _d(v: Any) -> Decimal | None:
    return None if v in (None, "") else Decimal(str(v))


def set_direction(
    s: Session,
    key: str,
    way: str,
    *,
    low: Decimal | None,
    high: Decimal | None,
    actor: str,
    today: dt.date,
    now: dt.datetime,
) -> Any:
    """The metric panel's Good when: the owner's choice, one new version and its event; an open
    suggestion for the number is closed (the owner chose). Raises ValueError on a bad range."""
    rec = next((r for r in service.active(s, ["metric"]) if r.key == key), None)
    if rec is None:
        raise LookupError(key)
    if way == "range" and not gd.can_range(rec.body):
        raise ValueError("a total over a period has no range")
    body = gd.body_with(rec.body, way, low=low, high=high, by="you", at=today)
    name = rec.body.get("name") or key
    v = service.apply(
        s,
        [service.put("metric", key, body)],
        actor=actor,
        reason=f"Good when for {name}: {gd.PHRASE[way]}",
    )
    if v is not None:
        changed(s, actor, key, rec.body, body, v.number)
        for p in s.scalars(
            sa.select(Proposal).where(
                Proposal.kind == KIND,
                Proposal.status == "open",
                Proposal.fingerprint == fingerprint(key),
            )
        ):
            p.status, p.decided_by, p.decided_at = "declined", actor, now
            record_event(
                s,
                actor=actor,
                action="proposal.declined",
                object_type="proposal",
                object_id=p.id,
                before={"status": "open"},
                after={"status": "declined", "kind": KIND, "why": "set on the number"},
            )
    return v


def changed(
    s: Session,
    actor: str,
    key: str,
    before: dict[str, Any],
    after: dict[str, Any],
    version: int | None,
) -> None:
    """Every change of a number's good direction writes its own event (before → after)."""

    def part(b: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in sorted(b.items()) if k.startswith("good_")}

    record_event(
        s,
        actor=actor,
        action="ontology.good_direction_changed",
        object_type="metric",
        object_id=key,
        before=part(before),
        after={**part(after), "version": version},
    )
