# SPDX-License-Identifier: Apache-2.0
"""#250 (0.45): a known pattern that names no numbers and no place covers nothing, so Home asks
which numbers it explains, with Othor AI's suggestion found by code; a drafted quarter-end
pattern names its table's numbers from the start."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from types import SimpleNamespace

from othor.engine.store import Point
from othor.ontology.questions import pattern_scope_candidates, scope_suggestions

QE = {
    "key": "qe",
    "name": "Quarter-end invoicing push",
    "window": {"kind": "quarter_end_days", "days": 5},
}


def _spec(rule=2, **pattern):
    return {
        "pattern_rule": rule,
        "order": ["invoiced", "owed", "cash"],
        "metrics": {
            "invoiced": {"name": "Invoiced value"},
            "owed": {"name": "Receivables over 60 days"},
            "cash": {"name": "Cash balance", "kind": "snapshot"},
        },
        "suppressions": [{**QE, **pattern}],
    }


def _points():
    out = []
    d = dt.date(2025, 1, 1)
    while d <= dt.date(2026, 11, 30):
        month_end = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        qe = d.month in (3, 6, 9, 12) and (month_end - d).days < 5
        out.append(Point("invoiced", "day", "", None, d, Decimal(220 if qe else 100)))
        out.append(Point("owed", "day", "", None, d, Decimal(100 + (d.day % 3))))
        out.append(Point("cash", "day", "", None, d, Decimal(500 if qe else 100)))
        d += dt.timedelta(days=1)
    return out


def test_the_numbers_that_move_on_the_dates_are_suggested():
    spec = _spec()
    assert scope_suggestions(spec, spec["suppressions"][0], _points()) == ["invoiced"]


def test_home_asks_which_numbers_an_unscoped_pattern_explains():
    (q,) = pattern_scope_candidates(_spec(), _points())
    assert q["kind"] == "pattern_scope" and q["subject"] == {
        "pattern": "qe",
        "metrics": ["invoiced"],
    }
    assert q["text"] == "Which numbers does quarter-end invoicing push explain?"
    assert q["why"] == "Othor AI suggests Invoiced value: it moves on these dates."
    assert q["quick_replies"] == ["Yes, these numbers", "Other numbers"]


def test_no_question_for_a_scoped_or_placed_pattern_or_an_older_spec():
    assert pattern_scope_candidates(_spec(metrics=["invoiced"]), _points()) == []
    assert pattern_scope_candidates(_spec(plant="Surat"), _points()) == []
    assert pattern_scope_candidates(_spec(confirmed=False), _points()) == []
    assert pattern_scope_candidates(_spec(rule=None), _points()) == []


def test_with_nothing_to_suggest_the_owner_names_the_numbers():
    (q,) = pattern_scope_candidates(_spec(), [])
    assert q["subject"]["metrics"] == [] and q["quick_replies"] == ["Other numbers"]


def test_a_drafted_quarter_end_pattern_names_its_tables_numbers(monkeypatch):
    from othor.ontology import service
    from othor.setup import discover

    inv = {"source": "erp", "schema": "erp", "table": "invoices"}
    recs = [
        SimpleNamespace(key="invoiced", body={"table": inv}),
        SimpleNamespace(key="credits", body={"table": {**inv, "table": "credit_notes"}}),
        SimpleNamespace(
            key="net",
            body={"formula": {"op": "-", "args": [{"metric": "invoiced"}, {"metric": "credits"}]}},
        ),
        SimpleNamespace(
            key="share", body={"formula": {"op": "/", "args": [{"metric": "net"}, {"metric": "x"}]}}
        ),
        SimpleNamespace(key="owed", body={"table": {**inv, "table": "receivables"}}),
    ]
    monkeypatch.setattr(service, "active", lambda s, types=None: recs)
    t = SimpleNamespace(source_name="erp", schema="erp", name="invoices")
    assert discover.table_metrics(None, t) == ["invoiced", "net"]  # type: ignore[arg-type]
    d = discover.Discovery(
        "pattern", "quarter_end_push", "", {}, [("known_pattern", "q", {"name": "Q"})]
    )
    (got,) = discover._scoped(None, [d], t)  # type: ignore[arg-type]
    assert got.rules == [("known_pattern", "q", {"name": "Q", "metrics": ["invoiced", "net"]})]
