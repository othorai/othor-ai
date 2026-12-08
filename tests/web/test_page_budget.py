# SPDX-License-Identifier: Apache-2.0
"""Server time per page under 300 ms (M11a, docs/10 M11), read from each response's
Server-Timing header on the steady 1 Nov night. Median of 5 after a warm-up. Needs
`make dev && make seed`."""

from __future__ import annotations

import os
import re
import statistics
import warnings

import pytest

from tests.needs import HAS_SITE
from tests.web.test_brief_web import _brief_id
from tests.web.test_chat_web import need_sources, sample  # noqa: F401
from tests.web.test_sweep_web import _fp, night  # noqa: F401

# The public repository's CI (the core alone, no website) runs on GitHub's shared runners, which
# took 402–554 ms on three pages on 29 Nov 2026 with the same code (othor-ai main, dbf959c): the
# budget there is twice ours, so a slow runner doesn't fail an outside contributor's pull request
BUDGET_MS = 300.0 if HAS_SITE else 600.0
# GitHub's runner runs this beside the rest of the web set in parallel: /home measured 343–364 ms
# there (0.52, 0.53) while 33 ms on a laptop with the same code (8 Dec 2026). There the budget is
# 450 ms and the per-page queries below are the strict guard; every page's times are printed as a
# warning so the runner's numbers stay visible.
if os.environ.get("GITHUB_ACTIONS") == "true" and HAS_SITE:
    BUDGET_MS = 450.0
pytestmark = pytest.mark.perf


def _server_ms(r) -> float:  # type: ignore[no-untyped-def]
    m = re.search(r"app;dur=([0-9.]+)", r.headers["server-timing"])
    assert m, r.headers.get("server-timing")
    return float(m.group(1))


def test_every_page_is_under_budget(night):  # noqa: F811
    env, h, cid, rid, svc = night
    bid = _brief_id(svc, cid)
    fp = _fp(svc, cid, rid, "net_hiding_gross")
    pages = [
        "/home",
        "/home?panel=questions",
        "/brief",
        f"/brief/{bid}",
        f"/brief/{bid}?view=full",
        f"/brief/{bid}/finding/{fp}",
        "/brief/archive",
        f"/brief/{bid}/edit",
        "/sweep",
        "/sweep?tab=watching",
        "/sweep?tab=suppressed",
        "/sweep?tab=resolved",
        f"/sweep/finding/{fp}",
        f"/sweep/finding/{fp}?tab=test",
        "/ontology",
        "/ontology?panel=history",
        "/ontology?metric=net_revenue",
        "/sources",
        "/settings",
    ]
    slow: dict[str, str] = {}
    seen: dict[str, str] = {}
    for path in pages:
        r = env.client.get(h + path)
        assert r.status_code == 200, (path, r.status_code)
        rs = [env.client.get(h + path) for _ in range(5)]
        times = [_server_ms(x) for x in rs]
        med = statistics.median(times)
        seen[path] = f"{med:.0f} ms ({rs[-1].headers['server-timing'].split(', ', 1)[-1]})"
        if med > BUDGET_MS:
            slow[path] = seen[path]
    warnings.warn("page times: " + "; ".join(f"{k} {v}" for k, v in seen.items()), stacklevel=1)
    assert slow == {}, f"over {BUDGET_MS:.0f} ms: {slow}"


def test_root_pages_are_fast(night):  # noqa: F811
    env, *_ = night
    env.app.state.services.settings.public_site = True  # the website pages (M11a, M12b)
    site = ("/", "/ips", "/ips.txt", "/security") if HAS_SITE else ()  # the website plug-in's
    for path in ("/login", "/signup", *site):
        assert env.client.get("http://othor.localhost" + path).status_code == 200, path
        times = [_server_ms(env.client.get("http://othor.localhost" + path)) for _ in range(5)]
        assert statistics.median(times) < 50, path


# --- database work per page (0.53): a count, the same on every machine ----------------------
# The ms budget above is noisy on shared runners: it flaked on GitHub three nights running and
# catches a slowdown late. A page's queries are deterministic, so each page has a budget a little
# above what it reads today (measured on release-053, 7 Dec 2026); a page that starts doing more
# database work fails here on any machine.
QUERY_BUDGET = {
    "/home": 90,
    "/home (8 briefs)": 90,
    "/home?panel=questions": 96,
    "/brief/{bid}": 40,
    "/sweep": 26,
    "/sweep/finding/{fp}": 38,
}


def _queries(r) -> int:  # type: ignore[no-untyped-def]
    m = re.search(r'db;dur=[0-9.]+;desc="(\d+) queries"', r.headers["server-timing"])
    assert m, r.headers.get("server-timing")
    return int(m.group(1))


def _more_briefs(svc, cid, rid, n: int) -> None:  # type: ignore[no-untyped-def]
    """`n` more briefs, each a copy of the first with its own issue of the night."""
    import copy

    import sqlalchemy as sa

    from othor.briefs.models import Brief, BriefIssue, BriefVersion
    from othor.core.tenancy import tenant_scope

    with svc.sf() as s, tenant_scope(cid):
        b0 = s.scalars(sa.select(Brief)).first()
        v0 = s.scalars(sa.select(BriefVersion).where(BriefVersion.brief_id == b0.id)).first()
        i0 = s.scalars(
            sa.select(BriefIssue).where(BriefIssue.brief_id == b0.id, BriefIssue.run_id == rid)
        ).first()
        for k in range(n):
            b = Brief(name=f"Copy {k + 2}", position=k + 1, current_version=v0.number)
            s.add(b)
            s.flush()
            s.add(
                BriefVersion(
                    brief_id=b.id,
                    number=v0.number,
                    body={**copy.deepcopy(v0.body), "name": b.name},
                    created_by="t",
                )
            )
            s.add(
                BriefIssue(
                    brief_id=b.id,
                    brief_version=i0.brief_version,
                    run_id=rid,
                    date=i0.date,
                    status=i0.status,
                    title=i0.title,
                    quiet=i0.quiet,
                    body=copy.deepcopy(i0.body),
                    issue_hash=i0.issue_hash,
                    prose=copy.deepcopy(i0.prose),
                )
            )
        s.commit()


def _measured(env, url):  # type: ignore[no-untyped-def]
    r = env.client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    rs = [env.client.get(url) for _ in range(5)]
    return statistics.median(_server_ms(x) for x in rs), max(_queries(x) for x in rs)


def test_every_page_reads_the_database_within_its_budget(night):  # noqa: F811
    env, h, cid, rid, svc = night
    bid = _brief_id(svc, cid)
    fp = _fp(svc, cid, rid, "net_hiding_gross")
    got = {}
    for key in ("/home", "/home?panel=questions", "/brief/{bid}", "/sweep", "/sweep/finding/{fp}"):
        got[key] = _measured(env, h + key.format(bid=bid, fp=fp))
    _more_briefs(svc, cid, rid, 7)
    got["/home (8 briefs)"] = _measured(env, h + "/home")
    for key, (ms, n) in got.items():
        print(f"PAGE {key}: {ms:.0f} ms, {n} queries")
    over = {k: n for k, (_ms, n) in got.items() if n > QUERY_BUDGET[k]}
    assert over == {}, f"over the query budget: {over}"


# --- rows read per page (Home speed, 8 Dec 2026) ------------------------------------------------
# On othor.ai Home took 1.1–2 s on the demo companies (5.6 s on a process's first visit) though it
# reads in ~60 ms here: a company with a year of nights has many specs (a new one per release and
# Business Model version, 200–430 KB each), thousands of stored findings and hundreds of issues of
# 20–30 KB, and Home read them whole: every spec for each source's card (no LIMIT), every
# finding row of every run for the Action plan's history, every issue body of 90 days. The count
# of rows each statement fetches is the same on every machine: these budgets catch it coming back.


def _old_specs(svc, cid, rid, n: int) -> None:  # type: ignore[no-untyped-def]
    """`n` older compilers' specs of the run's own Business Model version, as releases leave."""
    import datetime as dt

    import sqlalchemy as sa

    from othor.core.tenancy import tenant_scope
    from othor.engine.models import Run
    from othor.ontology.models import Spec

    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        sp = s.scalars(sa.select(Spec).where(Spec.id == run.spec_id)).one()
        for k in range(n):
            s.add(
                Spec(
                    ontology_version=sp.ontology_version,
                    compiler_version=f"old-{k}",
                    compiled=dict(sp.compiled),
                    hash=sp.hash,
                    content_hash=sp.content_hash,
                    created_at=sp.created_at - dt.timedelta(days=k + 1),
                )
            )
        s.commit()


def _past_nights(svc, cid, rid, n: int) -> None:  # type: ignore[no-untyped-def]
    """`n` more nights behind the run, as a company with history has: each with the run's
    findings and its briefs' issues, a day earlier each (kept out of Home's own run: manual and
    failed, so only what reads every stored night sees them)."""
    import copy
    import datetime as dt

    import sqlalchemy as sa

    from othor.briefs.models import BriefIssue
    from othor.core.tenancy import tenant_scope
    from othor.engine.models import Finding, Run

    with svc.sf() as s, tenant_scope(cid):
        run = s.scalars(sa.select(Run).where(Run.id == rid)).one()
        top = s.scalar(sa.select(sa.func.max(Run.number)))
        found = s.scalars(sa.select(Finding).where(Finding.run_id == rid)).all()
        issues = s.scalars(sa.select(BriefIssue).where(BriefIssue.run_id == rid)).all()
        cols = [c.key for c in Finding.__table__.columns if c.key not in ("id", "run_id")]
        for k in range(1, n + 1):
            r = Run(
                number=top + k,
                kind="manual",
                run_date=run.run_date - dt.timedelta(days=k),
                spec_id=run.spec_id,
                image_version=run.image_version,
                started_at=run.started_at,
                status="failed",
            )
            s.add(r)
            s.flush()
            for f in found:
                s.add(Finding(run_id=r.id, **{c: copy.deepcopy(getattr(f, c)) for c in cols}))
            for i in issues:
                s.add(
                    BriefIssue(
                        brief_id=i.brief_id,
                        brief_version=i.brief_version,
                        run_id=r.id,
                        date=i.date - dt.timedelta(days=k),
                        status=i.status,
                        title=i.title,
                        quiet=i.quiet,
                        body=copy.deepcopy(i.body),
                        issue_hash=i.issue_hash,
                        prose=copy.deepcopy(i.prose),
                    )
                )
        s.commit()


def _rows_loaded(env, url):  # type: ignore[no-untyped-def]
    """The rows of each table one view of `url` read whole (made into objects), by id."""
    import collections
    from typing import Any

    import sqlalchemy as sa

    from othor.briefs.models import BriefIssue
    from othor.engine.models import Finding
    from othor.ontology.models import Spec

    got: collections.defaultdict[str, set[Any]] = collections.defaultdict(set)
    hooks = []
    for model in (Spec, Finding, BriefIssue):

        def on_load(target, context, name=model.__tablename__):  # type: ignore[no-untyped-def]
            got[name].add(target.id)

        sa.event.listen(model, "load", on_load)
        hooks.append((model, on_load))
    try:
        assert env.client.get(url).status_code == 200
    finally:
        for model, fn in hooks:
            sa.event.remove(model, "load", fn)
    return got


def test_home_reads_one_spec_the_last_findings_and_no_whole_history(night):  # noqa: F811
    import sqlalchemy as sa

    from othor.core.tenancy import tenant_scope
    from othor.engine.models import Finding

    env, h, cid, rid, svc = night
    _more_briefs(svc, cid, rid, 7)
    _old_specs(svc, cid, rid, 6)
    _past_nights(svc, cid, rid, 10)
    with svc.sf() as s, tenant_scope(cid):
        fps = s.scalar(sa.select(sa.func.count(sa.distinct(Finding.fingerprint))))
    env.client.get(h + "/home")  # anything made once per process is made
    got = {k: len(v) for k, v in _rows_loaded(env, h + "/home").items()}
    print("HOME rows loaded:", got, "fingerprints", fps)
    # the run's spec (the current one is the same row here), never every older compiler's
    assert got.get("spec", 0) <= 2, got
    # tonight's findings and each finding's last stored row, not one per night it was seen in
    assert got.get("finding", 0) <= 2 * fps, (got, fps)
    # whole issues only for tonight's briefs (8), never every issue of the history
    assert got.get("brief_issue", 0) <= 8, got
