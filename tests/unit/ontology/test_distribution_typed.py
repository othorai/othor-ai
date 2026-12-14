# SPDX-License-Identifier: Apache-2.0
"""#145 (25 Nov 2026, a demo company): Sweep's question "Can Sweep look at each order's value
here?" had no way to be answered when the night found no suggested answer: a typed answer
("billing lines by invoice number") could only draft an owner or a pair rule. Now code reads the
typed answer against the column names of the tables the numbers are summed from (names only, never
rows), and drafts the number's single values; it waits for Apply like any drafted answer."""

from __future__ import annotations

import datetime as dt
import uuid

import sqlalchemy as sa

from othor.core.tenancy import tenant_scope
from othor.home import answers
from othor.ontology import service
from othor.ontology import suggest as sg
from othor.ontology.models import OntologyRecord, Question
from othor.ontology.types import validate_body
from tests.unit.ontology.test_suggest import _sample

TODAY = dt.date(2026, 11, 2)
NOW = dt.datetime(2026, 11, 2, 4, 0, tzinfo=dt.UTC)


def test_typed_column_and_number_draft_single_values(world) -> None:
    records, cat, _spec = _sample(world)
    got = sg.distribution_from_text(cat, records, "Orders value, one per order number")
    assert not isinstance(got, str), got
    key, body = got
    assert key == "orders_value"
    assert body["distribution"] == {"metric": "orders_value", "key": "order_no"}
    validate_body("metric", body)


def test_a_column_no_table_has_says_so(world) -> None:
    records, cat, _spec = _sample(world)
    got = sg.distribution_from_text(cat, records, "by shipment barcode")
    assert isinstance(got, str) and "column" in got


def test_a_personal_column_is_never_picked(world) -> None:
    records, cat, _spec = _sample(world)
    personal = {
        c.name
        for (_t, _k), r in records.items()
        if _t == "metric" and (tb := r.get("table"))
        for t in [cat.table(tb.get("source"), tb.get("schema"), tb.get("table"))]
        if t is not None
        for c in t.columns.values()
        if c.personal
    }
    for col in personal:
        got = sg.distribution_from_text(cat, records, col.replace("_", " "))
        assert isinstance(got, str) or got[1]["distribution"]["key"] != col


def _needs_q(s) -> Question:
    q = Question(
        text=sg.QUESTION["distribution"],
        why="",
        origin={},
        quick_replies=["We don't have this"],
        fingerprint=uuid.uuid4().hex,
        kind="needs",
        subject={"needs": "distribution", "suggestions": [], "decide": {}},
        rank_key="4|",
    )
    s.add(q)
    s.flush()
    return q


def test_typed_answer_drafts_without_a_model_and_applies(world, sample) -> None:
    with world.sf() as s, tenant_scope(world.cid):
        aov = next(r for r in service.active(s, ["metric"]) if r.key == "orders_value")
        if aov.body.get("distribution"):
            body = {k: v for k, v in aov.body.items() if k != "distribution"}
            ch = [service.put("metric", "orders_value", body, {})]
            service.apply(s, ch, actor="o", reason="t")
        q = _needs_q(s)
        out = answers.free_text(
            s,
            q,
            "Orders value, one per order number",
            actor="o",
            now=NOW,
            today=TODAY,
            draft=lambda i: None,  # no model: code reads the names
        )
        assert out.drafted and q.status == "open"
        assert answers.draft_lines(s, q) == ["Single values: Order value, one per order_no"]
        assert answers.apply_draft(s, q, actor="o", now=NOW)
        rec = s.scalars(
            sa.select(OntologyRecord).where(OntologyRecord.id == q.answer_record_id)
        ).one()
        d = rec.body["distribution"]
        assert (d["metric"], d["key"]) == ("orders_value", "order_no")


def test_an_unclear_answer_asks_for_the_column(world, sample) -> None:
    with world.sf() as s, tenant_scope(world.cid):
        q = _needs_q(s)
        out = answers.free_text(
            s, q, "not sure", actor="o", now=NOW, today=TODAY, draft=lambda i: None
        )
        assert not out.drafted and out.note and "column" in out.note
