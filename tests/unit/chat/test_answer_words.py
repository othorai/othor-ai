# SPDX-License-Identifier: Apache-2.0
"""#204 (tester #2, eval 31-33, 68-70): Home's questions answered in words are recorded. The
approval limit, the customer list and records that match are read by code from the owner's line
(figures from their digits, tables and columns by name), applied as the question's answer, and
the Sweep check turns on; key customers are saved; a missing fact is asked with chips."""

from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

import pytest

from othor.chat import answer_words as aw
from othor.chat import pending, questions
from othor.chat import service as chat
from othor.core import fmt
from othor.core.numbers import N
from othor.ontology import service
from othor.ontology.models import Question
from othor.ontology.questions import NEEDS_QUESTIONS

TODAY = dt.date(2026, 11, 30)
NOW = dt.datetime(2026, 11, 30, 4, 0, tzinfo=dt.UTC)


def _need(s: Any, need: str, rank: str) -> Question:
    q = Question(
        text=NEEDS_QUESTIONS[need],
        why="",
        origin={"rule": "detector_needs", "needs": need},
        quick_replies=["We don't have this"],
        fingerprint=uuid.uuid4().hex,
        kind="needs",
        subject={"needs": need, "suggestions": [], "decide": {"pick": None}},
        rank_key=rank,
        unblocks={"needs": need, "detectors": ["process_artefact"]},
    )
    s.add(q)
    s.flush()
    return q


def test_money_from_the_owners_digits() -> None:
    assert aw.money("The approval limit is ₹2,00,000 on expenses") == Decimal(200000)
    assert aw.money("it's 5 lakh") == Decimal(500000)
    assert aw.money("Key customers are C0039, C0033") is None
    assert aw.money("the limit is 5 lacs") == aw.money("₹5 lac") == Decimal(500000)
    assert aw.money("the limit is ₹2 million") == Decimal(2000000)  # never ₹2
    assert aw.money("$1.5 million") == Decimal(1500000)
    assert aw.money("$500 on expenses") == Decimal(500)
    assert aw.money("5 m of cloth") is None  # metres
    assert aw.key_customers("Key customers are C0039, C0033, C0051") == ["C0039", "C0033", "C0051"]


@pytest.mark.parametrize(
    ("currency", "limit"),
    [
        ("INR", "500"),
        ("INR", "200000"),
        ("INR", "15000000"),
        ("USD", "500"),
        ("USD", "25000"),
        ("USD", "2000000"),
        ("USD", "1500000000"),
    ],
)
def test_a_limit_chip_says_a_figure_code_can_read(currency: str, limit: str) -> None:
    """A chip sends "The approval limit on t.c is $2M" as the owner's line: read back, the limit
    is the same one, so the question isn't asked again."""
    with fmt.money_style(currency):
        said = N.show(N.money(Decimal(limit)), scale="auto")
    assert aw.money(f"The approval limit on expenses.amount is {said}") == Decimal(limit), said


def test_no_suggestion_asks_the_missing_fact_with_chips(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        _need(s, "threshold", "1|")
        (it,) = questions.build(s, TODAY)
        assert it["status"] == "needs_you" and it["choice"] is None  # not a Skip suggestion
        assert it["ask"]["question"] == "What's the approval limit, and on which amounts?"
        labels = [c["label"] for c in it["ask"]["chips"]]
        assert "expenses · amount" in labels
        assert pending.counts([it])["skip"] == 0


def test_answers_in_words_are_recorded_and_turn_the_checks_on(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        qt = _need(s, "threshold", "1|")
        qe = _need(s, "entity", "2|")
        qr = _need(s, "reconcile", "3|")
        items = questions.build(s, TODAY)
        got = aw.read(s, items, "The approval limit is ₹2,00,000 on expenses")
        assert got is not None and got.changed == 1
        items = got.items
        got = aw.read(
            s, items, "Yes, the customers table is our customer list. status = Active means active"
        )
        assert got is not None and got.changed == 1
        items = got.items
        got = aw.read(s, items, "Key customers are C0039, C0033, C0051")
        assert got is not None and "can only be left" not in got.said
        items = got.items
        by = {i["id"]: i for i in items}
        assert by[f"q:{qt.id}"]["status"] == "changed"
        assert by[f"q:{qe.id}"]["status"] == "changed"
        assert by[f"q:{qr.id}"]["status"] == "needs_you"  # not answered yet
        n = service.current_number(s)
        out = questions.apply(s, items, actor="o", now=NOW, today=TODAY)
        assert out["version"] == n + 1 and not out["not_applied"]
        assert qt.status == "answered" and qe.status == "answered" and qr.status != "answered"
        rule = next(r for r in service.active(s, ["rule"]) if r.key == "threshold_expenses_amount")
        assert rule.body["limit"] == "200000" and rule.body["column"] == "amount"
        bd = next(r for r in service.active(s, ["breakdown"]) if r.key == "customer")
        assert bd.body["entity"]["status_column"] == "status"
        assert bd.body["entity"]["active_values"] == ["Active"]
        assert bd.body["entity"]["metric"] == "net_revenue"
        names = {r.body["name"] for r in service.active(s, ["customer"])}
        assert names == {"C0039", "C0033", "C0051"}


def test_records_that_match_are_read_by_name(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        q = _need(s, "reconcile", "1|")
        items = questions.build(s, TODAY)
        got = aw.read(s, items, "invoices and orders match on the customer number")
        assert got is not None
        (it,) = [i for i in got.items if i["id"] == f"q:{q.id}"]
        body = it["options"][0]["change"]["body"]
        assert body["on"] == [["customer_id", "customer_id"]]
        assert body["table"]["table"] == "invoices" and body["to"]["table"] == "orders"


def test_the_questions_chat_reads_words_without_a_model(staples) -> None:  # type: ignore[no-untyped-def]
    with staples.session() as s:
        _need(s, "threshold", "1|")
        t = chat.thread(s, "questions")
        chat.open_set(s, t, TODAY)
        new = chat.reply(
            s, None, staples.cid, t, "The approval limit is ₹2,00,000 on expenses", actor="o"
        )
        assert new is not None and "ready to apply" in new.text
        assert "can only be left" not in new.text
        assert chat.dead_ends("Thanks. It can only be left for now. Bye.") == "Thanks. Bye."
