# SPDX-License-Identifier: Apache-2.0
"""The run ledger: input, output and run hashes, chained run to run (docs/02, docs/03).

- input_hash  = sha256 of the run's canonical `inputs/manifest.json`, which names the spec hash,
  the run date, kind and scope, and the canonical row hash of every input file;
- output_hash = sha256 of the canonical `outputs/outputs.json`;
- run_hash    = sha256(prev_run_hash | number | kind | spec hash | image | input | output).

Timestamps, durations and run ids never enter the manifest or the outputs, so two runs on the
same inputs have the same input and output hashes; their run hashes differ because the chain
moves on.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session

from othor.core.config import Settings
from othor.engine.models import Run
from othor.engine.store import RunFiles
from othor.ontology.models import Spec

SEALED = ("done", "partial")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run_hash(
    prev: str | None,
    number: int,
    kind: str,
    spec_hash: str,
    image_version: str,
    input_hash: str,
    output_hash: str,
) -> str:
    parts = [prev or "", str(number), kind, spec_hash, image_version, input_hash, output_hash]
    return sha("|".join(parts).encode())


def last_sealed(s: Session, before: int | None = None) -> Run | None:
    q = sa.select(Run).where(Run.status.in_(SEALED), Run.run_hash.is_not(None))
    if before is not None:
        q = q.where(Run.number < before)
    return s.scalars(q.order_by(Run.number.desc()).limit(1)).first()


def previous_by_date(
    s: Session,
    run_date: Any,
    number: int,
    kinds: tuple[str, ...] | None = None,
) -> Run | None:
    """The run a night compares with (#153, 26 Nov 2026): the latest sealed run (of `kinds`,
    made before run `number`) whose date is strictly earlier than `run_date`; on a tie, the
    highest number, i.e. the latest re-run of that date. Never a later date, so a backfill or a
    re-run of old nights compares with the night before it, or with nothing."""
    q = sa.select(Run).where(
        Run.status.in_(SEALED),
        Run.run_hash.is_not(None),
        Run.number < number,
        Run.run_date < run_date,
    )
    if kinds is not None:
        q = q.where(Run.kind.in_(kinds))
    return s.scalars(q.order_by(Run.run_date.desc(), Run.number.desc()).limit(1)).first()


def latest_per_date(runs: Iterable[Run]) -> list[Run]:
    """Of several runs, only the latest of each date (the highest number: a re-run of a date
    supersedes the runs of that date before it), oldest date first (#154)."""
    by_date: dict[Any, Run] = {}
    for r in runs:
        got = by_date.get(r.run_date)
        if got is None or r.number > got.number:
            by_date[r.run_date] = r
    return [by_date[d] for d in sorted(by_date)]


@dataclass
class Verify:
    runs: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def verify(s: Session, settings: Settings, company_id: object) -> Verify:
    """Walk the chain inside the company's tenant scope; recheck every stored hash."""
    out = Verify()
    prev: str | None = None
    runs = s.scalars(sa.select(Run).where(Run.status.in_(SEALED)).order_by(Run.number)).all()
    for r in runs:
        out.runs += 1
        label = f"#{r.number:04d}"
        if r.prev_run_hash != prev:
            out.problems.append(f"{label}: chain broken (previous hash doesn't match)")
        spec = s.scalars(sa.select(Spec).where(Spec.id == r.spec_id)).one()
        files = RunFiles(settings.runs_dir(r.company_id), r.id)
        if not files.manifest.exists() or not files.outputs_json.exists():
            out.problems.append(f"{label}: run files missing")
        else:
            if sha(files.manifest.read_bytes()) != r.input_hash:
                out.problems.append(f"{label}: inputs changed since the run")
            if sha(files.outputs_json.read_bytes()) != r.output_hash:
                out.problems.append(f"{label}: outputs changed since the run")
        expect = run_hash(
            r.prev_run_hash,
            r.number,
            r.kind,
            spec.hash,
            r.image_version,
            r.input_hash or "",
            r.output_hash or "",
        )
        if expect != r.run_hash:
            out.problems.append(f"{label}: run hash doesn't match its parts")
        prev = r.run_hash
    return out


def step_label(name: str) -> str:
    """'read:sales_dw' → 'reading sales_dw' (4h, 4e1, the 8c email)."""
    kind, _, src = name.partition(":")
    verb = {
        "read": "reading",
        "materialise": "storing",
        "backfill": "back-filling",
        "probes": "checking",
        "carry": "carrying over",
    }.get(kind)
    if verb and src:
        return f"{verb} {src}"
    # the steps with no source, in the owner's words (4e1, M12b): never "derive"
    return {
        "derive": "computing the baselines",
        "detect": "running the detectors",
        "forecast": "forecasting",
        "brief": "writing the briefs",
        "seal": "sealing the run",
    }.get(name, name)
