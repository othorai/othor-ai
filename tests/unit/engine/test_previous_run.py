# SPDX-License-Identifier: Apache-2.0
"""#153/#154 (26 Nov 2026): the previous run is chosen by date, never a later night; a night
never carries state from a later one; of several runs, only the latest of each date counts."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

from othor.engine.findings import not_later
from othor.engine.ledger import latest_per_date
from othor.engine.orchestrator import recorded_previous

D = dt.date


def _f(fp: str, first: str, resolved: str | None = None) -> dict:
    f = {"fingerprint": fp, "status": "open", "first_seen": {"date": first}}
    if resolved:
        f |= {"status": "resolved", "resolved": {"date": resolved}}
    return f


def test_a_previous_run_dated_on_or_after_tonight_carries_nothing():
    prev = [_f("a", "2026-11-02"), _f("b", "2026-10-01", "2026-11-24")]
    watches = [{"id": "w", "status": "breached", "breached_since": "2026-11-20"}]
    later = {"id": "x", "number": 61, "date": "2026-11-24"}
    assert not_later(prev, watches, later, D(2026, 9, 25)) == ([], [])
    same = {"id": "x", "number": 61, "date": "2026-09-25"}
    assert not_later(prev, watches, same, D(2026, 9, 25)) == ([], [])
    assert not_later(prev, watches, None, D(2026, 9, 25)) == ([], [])


def test_a_finding_or_watch_dated_after_tonight_is_not_carried():
    prev = [
        _f("kept", "2026-09-01"),
        _f("fixed_later", "2026-09-01", "2026-11-24"),
        _f("seen_later", "2026-10-10"),
    ]
    watches = [
        {"id": "w1", "status": "breached", "breached_since": "2026-09-20"},
        {"id": "w2", "status": "breached", "breached_since": "2026-11-20"},
        {"id": "w3", "status": "ok", "breached_since": None},
    ]
    before = {"id": "x", "number": 3, "date": "2026-09-24"}
    kept, ws = not_later(prev, watches, before, D(2026, 9, 25))
    assert [f["fingerprint"] for f in kept] == ["kept"]
    assert [w["id"] for w in ws] == ["w1", "w3"]


def test_a_context_from_before_records_no_previous_run():
    assert recorded_previous({}, "detecting") == (False, None)
    assert recorded_previous({"previous": {"detecting": None}}, "detecting") == (True, None)
    rid = "7f1c2b9e-0000-4000-8000-000000000001"
    got = recorded_previous({"previous": {"brief": {"id": rid, "number": 2}}}, "brief")
    assert got[0] and str(got[1]) == rid


def test_only_the_latest_run_of_each_date_counts():
    def run(number: int, day: D) -> SimpleNamespace:
        return SimpleNamespace(number=number, run_date=day)

    runs = [
        run(1, D(2026, 11, 2)),
        run(2, D(2026, 11, 3)),
        run(9, D(2026, 11, 2)),
        run(5, D(2026, 11, 1)),
    ]
    got = latest_per_date(runs)
    assert [(r.number, r.run_date.day) for r in got] == [(5, 1), (9, 2), (2, 3)]
