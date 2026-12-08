# SPDX-License-Identifier: Apache-2.0
"""Warm after a start (0.50.1 speed fix, 6 Dec 2026): each company's latest issues, when their
run was sealed under an earlier figure style or earlier brief rules, are made again in today's
words once by the worker and kept in the run's derived files (`othor.briefs.made_cache`), so the
first Home, brief page, email or PDF after a deploy reads them instead of making them in the
request (Home took 2.4–26 s on othor.ai after 0.50 bumped the figure style).

On worker start, `queue_all` queues one job per run that needs it: the run of each brief's
latest issue, for every company not deleted (paused and frozen companies too: they never get a
new night). A run sealed by today's rules needs nothing (its words are already today's), so the
nightly runs queue nothing. Low priority: the runner hands out a warm job only when no other job
is waiting. Idempotent: one job per run and release (its dedupe key), and a job whose files are
already there stops at once; a killed worker's job runs again and writes the same bytes. No
model, nothing stored in the database, nothing sealed changes (rule 2).

payload: {"run_id"}
"""

from __future__ import annotations

import datetime as dt
import logging
import uuid
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import Session, sessionmaker

from othor.core.models import Company
from othor.core.tenancy import system_scope, tenant_scope
from othor.jobs.models import Job
from othor.jobs.runner import WorkerContext

log = logging.getLogger("othor.jobs.warm_job")

KIND = "warm"  # othor.jobs.runner.WARM
MAX_RUNS = 3  # a company's runs warmed on a start (its briefs' latest issues)
MAX_JOBS = 1000  # all companies' warm jobs queued on one start
DAYS = 35  # a brief's latest issue is looked for this far back from the company's newest


def dedupe_key(run_id: Any) -> str:
    from othor import __version__

    return f"{KIND}:{run_id}:{__version__}"[:80]


def latest_runs(s: Session) -> list[uuid.UUID]:
    """The runs of each brief's latest issue (inside the company's tenant scope), newest first,
    at most MAX_RUNS."""
    from othor.briefs.models import BriefIssue

    newest = s.scalars(sa.select(sa.func.max(BriefIssue.date))).first()
    if newest is None:
        return []
    rows = s.execute(
        sa.select(BriefIssue.brief_id, BriefIssue.run_id)
        .where(BriefIssue.date >= newest - dt.timedelta(days=DAYS))
        .order_by(BriefIssue.date.desc(), BriefIssue.created_at.desc())
    ).all()
    seen: set[uuid.UUID] = set()
    out: list[uuid.UUID] = []
    for brief_id, run_id in rows:
        if brief_id in seen:
            continue
        seen.add(brief_id)
        if run_id not in out:
            out.append(run_id)
    return out[:MAX_RUNS]


def queue_all(sf: sessionmaker[Session], settings: Any, now: dt.datetime) -> int:
    """On worker start: one warm job per run that needs it (see the module). Returns how many
    were queued. Never fails the worker's start."""
    from othor.briefs import shown_issue
    from othor.engine.models import Run
    from othor.jobs.queue import enqueue

    with sf() as s, system_scope("worker start: warm old issues"):
        companies = list(
            s.scalars(
                sa.select(Company.id).where(Company.deleted_at.is_(None)).order_by(Company.id)
            )
        )
    queued = 0
    for cid in companies:
        if queued >= MAX_JOBS:
            break
        try:
            with sf() as s, tenant_scope(cid):
                for rid in latest_runs(s):
                    key = dedupe_key(rid)
                    if s.scalars(sa.select(Job.id).where(Job.dedupe_key == key)).first():
                        continue  # queued before for this release: done or on its way
                    run = s.scalars(sa.select(Run).where(Run.id == rid)).first()
                    if run is None or not shown_issue.needs_making(settings, run):
                        continue
                    enqueue(s, KIND, {"run_id": str(rid)}, dedupe_key=key)
                    queued += 1
                s.commit()
        except Exception:  # one company's trouble never stops the others or the worker
            log.warning("warm jobs not queued for a company", exc_info=True)
    if queued:
        log.info("queued warm jobs", extra={"jobs": queued})
    return queued


def run(ctx: WorkerContext, job: Job) -> None:
    from othor.briefs import shown_issue
    from othor.engine.models import Run
    from othor.ontology.models import Spec

    rid = uuid.UUID(str((job.payload or {})["run_id"]))
    with ctx.sf() as s, tenant_scope(job.company_id):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).first()
        if run is None:
            return
        spec = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one().compiled
        # 0.52: the second make in the company's currency now, when it isn't the run's own
        now_cur = shown_issue.company_currency(s, run.company_id)
        other = "" if now_cur == shown_issue.run_currency(spec) else now_cur
        if not shown_issue.needs_making(ctx.settings, run, currency_moved=bool(other)):
            return
        names = shown_issue.source_names(s, run.company_id)
        if shown_issue.made_ready(ctx.settings, run, names, currency=other):
            return
        s.expunge(run)
    shown_issue.warm(ctx.settings, run, spec, names, currency=now_cur)
