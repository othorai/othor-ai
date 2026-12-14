# SPDX-License-Identifier: Apache-2.0
"""0.50.1 speed fix: a frozen company's night, sealed under older rules, is made again in today's
words once and kept beside the run (`othor.briefs.made_cache`). A restarted web process reads it:
Home stays fast and never calls `step.make`; the page is the same; replay still matches byte for
byte; the worker's warm job makes it after a start, once. Needs `make dev && make seed`."""

from __future__ import annotations

import time
from typing import Any

import pytest
import sqlalchemy as sa

from othor.briefs import shown_issue, step
from othor.briefs.models import BriefIssue
from othor.core.tenancy import tenant_scope
from othor.engine.context import EngineContext
from othor.engine.models import Run
from othor.engine.replay import replay
from othor.engine.store import RunFiles
from othor.jobs import warm_job
from othor.jobs.models import Job
from othor.jobs.runner import WorkerContext, run_pending
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_frozen_company import frozen  # noqa: F401
from tests.web.test_same_counts import _text

HOME_BOUND_S = 3.0  # a warm Home on the sample takes ~0.1 s on a laptop; CI is slower


def _derived(svc: Any, cid: Any, rid: Any) -> list[str]:
    d = RunFiles(svc.settings.runs_dir(cid), rid).root / "derived"
    return sorted(p.name for p in d.glob("made_*.json")) if d.is_dir() else []


def _no_make(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("step.make called at display")

    monkeypatch.setattr(step, "make", boom)


def test_home_reads_the_derived_file_after_a_restart(frozen, monkeypatch) -> None:  # noqa: F811
    env, h, cid, rid, svc = frozen
    shown_issue._MADE.clear()
    assert _derived(svc, cid, rid) == []
    first = _text(env.client.get(h + "/home").text)
    names = _derived(svc, cid, rid)
    assert [n.split("_")[1] for n in names] == ["now", "own"]

    shown_issue._MADE.clear()  # a restart, or the other web process
    _no_make(monkeypatch)
    t = time.perf_counter()
    again = env.client.get(h + "/home")
    took = time.perf_counter() - t
    assert again.status_code == 200
    assert _text(again.text) == first
    # Home review (0.53): the goal in the action plan row, its figures on lines apart
    assert "at today’s pace ₹56.7 Cr against the ₹60 Cr goal" in " ".join(first.split())
    assert took < HOME_BOUND_S, took
    with svc.sf() as s, tenant_scope(cid):
        bid = s.scalars(sa.select(BriefIssue.brief_id)).first()
    assert env.client.get(f"{h}/brief/{bid}?view=full").status_code == 200

    # the derived folder is outside everything replay compares: the run still matches
    ectx = EngineContext(svc.settings, svc.sf, svc.key, clock=svc.clock)
    monkeypatch.undo()
    with tenant_scope(cid):
        assert replay(ectx, rid).ok
    assert _derived(svc, cid, rid) == names


def test_the_warm_job_makes_it_once_after_a_start(frozen, monkeypatch) -> None:  # noqa: F811
    env, h, cid, rid, svc = frozen
    shown_issue._MADE.clear()
    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        assert shown_issue.needs_making(svc.settings, run)
    ctx = WorkerContext(svc.settings, svc.sf, svc.key, clock=svc.clock)
    assert warm_job.queue_all(svc.sf, svc.settings, svc.clock()) == 1
    assert warm_job.queue_all(svc.sf, svc.settings, svc.clock()) == 0  # one per run and release
    with svc.sf() as s, tenant_scope(cid):
        (job,) = s.scalars(sa.select(Job).where(Job.kind == warm_job.KIND)).all()
        assert job.payload == {"run_id": str(rid)}
    run_pending(ctx)
    with svc.sf() as s, tenant_scope(cid):
        assert s.scalars(sa.select(Job.status).where(Job.kind == warm_job.KIND)).one() == "done"
    names = _derived(svc, cid, rid)
    assert len(names) == 2
    data = {
        n: (RunFiles(svc.settings.runs_dir(cid), rid).root / "derived" / n).read_bytes()
        for n in names
    }

    # idempotent: the same job again finds its files and makes nothing; Home makes nothing
    shown_issue._MADE.clear()
    _no_make(monkeypatch)
    warm_job.run(ctx, job)
    assert env.client.get(h + "/home").status_code == 200
    monkeypatch.undo()
    # and made again from nothing it is the same bytes (same inputs, same bytes)
    for n in names:
        (RunFiles(svc.settings.runs_dir(cid), rid).root / "derived" / n).unlink()
    shown_issue._MADE.clear()
    warm_job.run(ctx, job)
    assert {
        n: (RunFiles(svc.settings.runs_dir(cid), rid).root / "derived" / n).read_bytes()
        for n in names
    } == data


def test_a_warm_job_waits_behind_every_other_job(frozen) -> None:  # noqa: F811
    from othor.jobs.queue import enqueue
    from othor.jobs.runner import claim

    _env, _h, cid, _rid, svc = frozen
    ctx = WorkerContext(svc.settings, svc.sf, svc.key, clock=svc.clock)
    assert warm_job.queue_all(svc.sf, svc.settings, svc.clock()) == 1
    with svc.sf() as s, tenant_scope(cid):
        enqueue(s, "replay", {"run_id": "x"}, dedupe_key="test:after-warm")
        s.commit()
    got = claim(ctx)
    assert got is not None
    with svc.sf() as s, tenant_scope(cid):
        assert s.scalars(sa.select(Job.kind).where(Job.id == got[0])).one() != warm_job.KIND
