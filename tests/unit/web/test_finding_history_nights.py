# SPDX-License-Identifier: Apache-2.0
"""A finding's History, one row per night (0.47.1, ABG run #0329): a date run three times showed
"Found · ₹31.3 L" three times, and each resolved night repeated the open figure ("Resolved ·
₹48.3 Cr involved"). The latest run of a date wins, and "Resolved" carries no money."""

from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy.orm import Session, sessionmaker

from othor.core.tenancy import tenant_scope
from othor.engine.models import Finding, Run
from othor.ontology.models import Spec
from othor.web import sweep_view as sv

FP = "fp-history"


def _run(s: Session, spec: Spec, number: int, day: dt.date) -> Run:
    r = Run(
        number=number,
        kind="nightly",
        run_date=day,
        spec_id=spec.id,
        image_version="test",
        started_at=dt.datetime(2026, 12, 3, tzinfo=dt.UTC),
        status="done",
    )
    s.add(r)
    s.flush()
    return r


def _finding(s: Session, run: Run, status: str, change: str, money: str) -> None:
    s.add(
        Finding(
            run_id=run.id,
            fingerprint=FP,
            detector="changepoint",
            metric="primary_value",
            state="measured",
            money=money,
            status=status,
            change=change,
            first_seen_run=1,
            days_open=1,
            body={"money": money},
        )
    )


def test_one_row_a_night_and_no_stale_money_when_resolved(
    session_factory: sessionmaker[Session], two_companies: tuple[uuid.UUID, uuid.UUID]
) -> None:
    a, _ = two_companies
    with session_factory() as s, tenant_scope(a):
        spec = Spec(ontology_version=1, compiler_version="t", compiled={}, hash="h")
        s.add(spec)
        s.flush()
        for n, day in ((320, 22), (321, 23)):
            _finding(s, _run(s, spec, n, dt.date(2026, 11, day)), "resolved", "Resolved", "4.83e8")
        for n in (326, 327, 329):
            _finding(s, _run(s, spec, n, dt.date(2026, 11, 24)), "open", "New", "3130000")
        s.flush()
        rows = [r for r in sv.history(s, {"fingerprint": FP})[0] if r["run"] is not None]
    # resolved two nights running is said once, on the first night (the finding panel review)
    assert [(r["on"].day, r["run"]) for r in rows] == [(24, 329), (22, 320)]
    assert rows[0]["what"].startswith("Found · ")
    assert [r["what"] for r in rows[1:]] == ["Resolved"]


def test_an_older_runs_panel_stops_at_its_night_and_says_when_it_was_resolved(
    session_factory: sessionmaker[Session], two_companies: tuple[uuid.UUID, uuid.UUID]
) -> None:
    """The finding panel review (owner, 7 Dec 2026): run #0002's panel never lists 3 and 4 Nov."""
    a, _ = two_companies
    with session_factory() as s, tenant_scope(a):
        spec = Spec(ontology_version=1, compiler_version="t", compiled={}, hash="h")
        s.add(spec)
        s.flush()
        runs = {}
        for n, st, ch in ((1, "open", "New"), (2, "open", "Open"), (3, "resolved", "Resolved")):
            runs[n] = _run(s, spec, n, dt.date(2026, 11, n))
            _finding(s, runs[n], st, ch, "3130000")
        s.flush()
        rows, later = sv.history(s, {"fingerprint": FP}, upto=runs[2])
    assert [r["on"].day for r in rows] == [2, 1]
    assert later == "Resolved on 3 Nov"


def test_a_resolved_finding_says_so_in_its_head() -> None:
    f = {"status": "resolved", "resolved": {"date": "2026-11-02", "reason": "x"}}
    assert sv.held(f) == {"kind": "resolved", "tag": "Resolved on 2 Nov", "undo": ""}
    s = {"status": "snoozed", "snoozed_until": "2026-12-14"}
    assert sv.held(s)["tag"] == "Snoozed until 14 Dec"
    assert sv.held({"status": "open"}) is None
