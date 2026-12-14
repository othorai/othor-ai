# SPDX-License-Identifier: Apache-2.0
"""#153 (26 Nov 2026): nights run out of order (a backfill, a re-run of old nights) compare with
the latest run dated strictly before them, never with a later night: no negative date gap, no
stale fixed items, no state carried from the future; each night records the runs it compared
with in its context, and every run replays byte for byte. Needs `make dev && make seed`."""

from __future__ import annotations

import datetime as dt

import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from othor.engine.models import Finding, Run
from othor.engine.orchestrator import CONTEXT, PREVIOUS, _previous_detecting
from othor.engine.replay import replay
from othor.engine.store import read_json
from tests.integration.test_run_sample import FIRST, _files, _run, world  # noqa: F401

D = dt.timedelta


def _later(ctx, cid, rid, day: dt.date) -> list[str]:
    """Every sign of a later night in a run's findings: a negative day count, or a date after
    the run's own."""
    bad = []
    for f in read_json(_files(ctx, cid, rid).outputs / "findings.json") or []:
        if int(f.get("days_open") or 0) < 0:
            bad.append(f"{f['fingerprint']}: day {f['days_open']}")
        for k in ("first_seen", "resolved"):
            when = (f.get(k) or {}).get("date")
            if when and dt.date.fromisoformat(when) > day:
                bad.append(f"{f['fingerprint']}: {k} {when} after {day}")
    return bad


def test_a_backfill_compares_with_the_night_before_it_never_a_later_one(world):  # noqa: F811
    ctx, cid, _ = world
    d2, d3, d4 = FIRST + D(days=1), FIRST + D(days=2), FIRST + D(days=3)
    # nights 3 Nov and 4 Nov, then a backfill of 2 Nov and a re-run of 3 Nov
    n3 = _run(ctx, cid, kind="nightly", run_date=d3)
    n4 = _run(ctx, cid, kind="nightly", run_date=d4)
    b2 = _run(ctx, cid, kind="nightly", run_date=d2)
    r3 = _run(ctx, cid, kind="nightly", run_date=d3)

    def recorded(rid):
        return read_json(_files(ctx, cid, rid).inputs / CONTEXT)[PREVIOUS]

    # the backfill of 2 Nov: nothing dated before it, so it compares with nothing (by number it
    # would have been 4 Nov's run, #153)
    assert recorded(b2) == {"detecting": None, "brief": None, "sealed": None}
    assert read_json(_files(ctx, cid, b2).inputs / CONTEXT)["previous_findings"] == []
    with ctx.sf() as s, tenant_scope(cid):
        runs = {r.id: r for r in s.scalars(sa.select(Run))}
        assert _previous_detecting(s, runs[b2]).id == n4  # the old rule's mistake
        # the re-run of 3 Nov compares with 2 Nov's backfill, not 4 Nov's night
        got = recorded(r3)["detecting"]
        assert got["id"] == str(b2) and got["date"] == d2.isoformat()
        assert recorded(r3)["brief"]["id"] == str(b2)
        # 4 Nov compared with 3 Nov; 3 Nov (the first night) with nothing
        assert recorded(n4)["detecting"]["id"] == str(n3)
        assert recorded(n3)["detecting"] is None
        # first seen in the rows: from the run compared with, never a later night
        for rid in (n3, n4, b2, r3):
            for f in s.scalars(sa.select(Finding).where(Finding.run_id == rid)):
                assert f.days_open >= 0
                assert runs_number_date(runs, f.first_seen_run) <= runs[rid].run_date
    for rid, day in ((n3, d3), (n4, d4), (b2, d2), (r3, d3)):
        assert _later(ctx, cid, rid, day) == [], day
    with tenant_scope(cid):
        for rid in (n3, n4, b2, r3):
            assert replay(ctx, rid).ok


def runs_number_date(runs, number: int) -> dt.date:
    return next(r.run_date for r in runs.values() if r.number == number)
