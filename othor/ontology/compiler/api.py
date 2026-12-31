# SPDX-License-Identifier: Apache-2.0
"""Compile an Ontology version into a stored, hashed, immutable spec."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.events import SYSTEM_ACTOR, record_event
from othor.core.models import Company
from othor.ontology import content, service
from othor.ontology.compiler.build import (
    COMPILER_VERSION,
    LeaveOut,
    compile_records,
    reject_reason,
)
from othor.ontology.compiler.catalog import Catalog, load_catalog
from othor.ontology.compiler.render import CompileError, PersonalColumnRejected
from othor.ontology.models import OntologyVersion, Spec


def canonical(doc: Any) -> str:
    """Sorted keys, no whitespace, exact numbers: the bytes the hash is taken over."""

    def default(o: Any) -> Any:
        if isinstance(o, Decimal):
            return str(o)
        if hasattr(o, "isoformat"):
            return o.isoformat()
        raise TypeError(f"not canonical JSON: {type(o).__name__}")

    def check(o: Any) -> None:
        if isinstance(o, float):
            raise TypeError("floats are not allowed in a spec (use decimal strings)")
        if isinstance(o, dict):
            for v in o.values():
                check(v)
        elif isinstance(o, list):
            for v in o:
                check(v)

    check(doc)
    return json.dumps(
        doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=default
    )


def spec_hash(doc: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(doc).encode()).hexdigest()


def company_settings(c: Company) -> dict[str, Any]:
    return {
        "fiscal_year_start_month": c.fiscal_year_start_month,
        "timezone": c.timezone,
        "currency": c.currency,
        "number_format": c.number_format,
        "week_starts": "monday",
    }


DECIDED = "othor_ai"  # source_ref["decided_by"] on a record Let Othor AI decide applied


def decided_families(s: Session, v: int) -> list[str]:
    """The Sweep families that read a record decided by Othor AI and not yet confirmed (v0.12,
    docs/plans/let-othor-ai-decide.md): their findings are capped at Assessed · Medium."""
    out = set()
    for r in service.active_at(s, v):
        if (r.source_ref or {}).get("decided_by") != DECIDED:
            continue
        kind = (r.body or {}).get("kind")
        if r.type == "rule" and kind in ("pair", "reconcile"):
            out.add(f"{kind}:{r.key}")
        elif r.type == "rule" and kind == "threshold":
            out.add(f"process_artefact:{r.key}")
        elif r.type == "breakdown":
            out.add(f"entity:{r.key}")
        elif r.type == "metric":
            out.add(f"bimodal_average:{r.key}")
    return sorted(out)


Records = dict[tuple[str, str], dict[str, Any]]


def _records_at(s: Session, v: int) -> Records:
    return {(r.type, r.key): r.body for r in service.active_at(s, v)} if v else {}


def _stored(s: Session, v: int) -> list[Spec]:
    """This compiler's specs of a version, oldest first: one, and another for each time a column
    turned out to be personal (or no longer) since (#425)."""
    rows = s.scalars(sa.select(Spec).where(Spec.ontology_version == v)).all()
    mine = [r for r in rows if r.compiler_version.split("+")[0] == COMPILER_VERSION]
    return sorted(mine, key=lambda r: int(r.compiler_version.partition("+")[2] or 0))


def _sql_in(o: Any) -> list[str]:
    if isinstance(o, str):
        return [o] if o.lstrip("( \n").upper().startswith(("SELECT", "WITH")) else []
    kids = o.values() if isinstance(o, dict) else o if isinstance(o, list) else ()
    return [x for k in kids for x in _sql_in(k)]


def names_personal(doc: dict[str, Any], cat: Catalog) -> bool:
    """A stored spec has SQL that names a column marked personal since it was compiled. The same
    guard that would refuse the statement in the night."""
    from othor.connectors.sql.query_log import PersonalColumnInQuery, guard_sql, personal_map

    personal = personal_map(cat.tables.values())
    try:
        for sql in _sql_in({"m": doc.get("metrics"), "p": doc.get("probes")}):
            guard_sql(sql, personal)
    except PersonalColumnInQuery:
        return True
    return False


def left_out_before(
    s: Session, company: Company, records: Records, cat: Catalog, v: int
) -> LeaveOut | None:
    """For a change made on top of version `v`: what that version already leaves out because a
    column became personal, unless the change touches it. So one such number never blocks another
    change, and a change that newly names a personal column is still refused."""
    if not v:
        return None
    before = _records_at(s, v)
    seen = LeaveOut()
    compile_records(before, cat, company_settings(company), v, seen)
    same = {k for (t, k), b in records.items() if t == "metric" and before.get((t, k)) == b}
    numbers = {k for (t, k) in records if t == "metric"}
    return LeaveOut({n for n in seen.left if n.split(":")[0] not in numbers - same})


def compile_change(s: Session, company: Company, records: Records) -> dict[str, Any]:
    """A candidate of the live Business Model, compiled and not stored (version 0)."""
    cat, settings = load_catalog(s), company_settings(company)
    try:
        return compile_records(records, cat, settings, 0)
    except PersonalColumnRejected:
        less = left_out_before(s, company, records, cat, service.current_number(s) or 0)
        return compile_records(records, cat, settings, 0, less)


def compile_version(
    s: Session,
    company: Company,
    version: int | None = None,
    *,
    actor: str = SYSTEM_ACTOR,
    night: bool = False,
) -> Spec:
    """Compile the live records at `version` (default: the latest). An unchanged version
    returns its existing spec for this compiler; the spec table is append-only, so a new compiler
    adds a spec for the same version and earlier runs keep the one they ran.

    `night`: a nightly run is starting. A number on a column that became personal is left out,
    never the whole night, and a stored spec that names such a column is compiled again (#425)."""
    v = version if version is not None else service.current_number(s)
    row = (
        s.scalars(sa.select(OntologyVersion).where(OntologyVersion.number == v)).first()
        if v
        else None
    )
    if (
        row is not None
        and v > 1
        and content.is_citation_only(row)
        and decided_families(s, v) == decided_families(s, v - 1)
    ):
        # "Source updated" (M10b): the same records, so the same spec as the version before
        return compile_version(s, company, v - 1, actor=actor, night=night)
    stored = _stored(s, v)
    if stored:
        last = stored[-1]
        # one that left something out is compiled again each night, so a number comes back when
        # its column does
        again = night and (
            bool(last.compiled.get("left_out")) or names_personal(last.compiled, load_catalog(s))
        )
        if not again:
            return last
    records, cat = _records_at(s, v), load_catalog(s)
    try:
        settings = company_settings(company)
        try:
            doc = compile_records(records, cat, settings, v, LeaveOut() if night else None)
        except PersonalColumnRejected:
            less = left_out_before(s, company, records, cat, v - 1) if v > 1 else None
            if less is None or not less.allowed:
                raise
            doc = compile_records(records, cat, settings, v, less)
        decided = decided_families(s, v) if v else []
        if decided:  # only then: a company without one compiles the same spec as before
            doc["decided_by_ai"] = decided
    except CompileError as e:
        record_event(
            s,
            actor=actor,
            action="spec.rejected",
            object_type="ontology_version",
            object_id=str(v),
            after=reject_reason(e),
        )
        raise
    h = spec_hash(doc)
    if stored and stored[-1].hash == h:
        return stored[-1]
    spec = Spec(
        ontology_version=v,
        compiler_version=COMPILER_VERSION + (f"+{len(stored)}" if stored else ""),
        compiled=doc,
        hash=h,
        content_hash=content.compiled_hash(doc),
    )
    s.add(spec)
    s.flush()
    record_event(
        s,
        actor=actor,
        action="spec.compiled",
        object_type="spec",
        object_id=spec.id,
        after={"ontology_version": v, "hash": h, "metrics": len(doc["metrics"])},
    )
    return spec
